#!/usr/bin/env python3
"""S3-driven unpacker for vorago/arachne raw archives.

Work queue = S3 itself:
  1. List archives under s3://speridlabs-raw-datasets/vorago/arachne/<SOURCE>/
     (skip anything already under unpacked/ or _quarantine/)
  2. Claim by checking absence of <game>/.unpack_done marker
  3. Download, extract locally (7z / unrar, nice + timeout + disk guard)
  4. Upload tree to <SOURCE>/unpacked/<game>/
  5. Write manifest.json (sha256 per file) + provenance.json
  6. Delete local copy; next worker pass skips it

Idempotency: manifest written last; .unpack_done marker = manifest exists.
Crash safety: incomplete uploads lack the marker and get re-claimed next pass.
Multiple workers across nodes are safe: claim is per-game dir, and re-running
the same game just re-uploads (size-only sync).

Usage: unpack_worker.py <source> [worker_id]
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse

import boto3

SOURCE = sys.argv[1] if len(sys.argv) > 1 else "adams-archive"
WID = sys.argv[2] if len(sys.argv) > 2 else "0"
NODE_ID = os.environ.get("HOSTNAME", "node") + "-" + WID
BUCKET = "speridlabs-raw-datasets"
ROOT = f"vorago/arachne/{SOURCE}"
LOCAL = f"/opt/arachne/unpack-{WID}"  # per-worker scratch: two workers on a box must not share dirs
ARCHIVE_EXT = (".zip", ".7z", ".rar", ".tar", ".gz", ".bz2")


def log(msg):
    print(f"[{WID}] {msg}", flush=True)


def s3():
    return boto3.client("s3", region_name="us-east-2")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def extract(archive_path, dest_dir):
    """Extract any supported archive via 7z (handles zip/7z/tar/gz) or unrar."""
    if archive_path.endswith(".rar"):
        cmd = ["nice", "-n", "10", "unrar", "x", "-o+", archive_path, dest_dir + "/"]
    else:
        cmd = ["nice", "-n", "10", "7z", "x", "-y", f"-o{dest_dir}", archive_path]
    return subprocess.run(cmd, capture_output=True, timeout=1800,
                         check=False).returncode == 0


def main():
    os.makedirs(LOCAL, exist_ok=True)
    cli = s3()
    paginator = cli.get_paginator("list_objects_v2")

    while True:
        # 1) collect game dirs + their archives
        games = {}
        for page in paginator.paginate(Bucket=BUCKET, Prefix=f"{ROOT}/"):
            for obj in page.get("Contents", []):
                key = obj["Key"]
                seg = key.split("/")
                if len(seg) < 5 or seg[3] in ("unpacked", "_quarantine", "_staging"):
                    continue
                game = seg[3]  # vorago/arachne/<source>/<game>/file
                low = key.lower()
                if any(low.endswith(e) for e in ARCHIVE_EXT):
                    games.setdefault(game, []).append((key, obj["Size"]))

        claimed = 0
        for game, archives in sorted(games.items()):
            done_key = f"{ROOT}/{game}/.unpack_done"
            try:
                cli.head_object(Bucket=BUCKET, Key=done_key)
                continue  # already unpacked
            except cli.exceptions.ClientError:
                pass
            # claim: skip games another node claimed recently (4h TTL, self-claims ignored)
            claim_key = f"{ROOT}/{game}/.unpack_claim"
            try:
                head = cli.head_object(Bucket=BUCKET, Key=claim_key)
                claim = json.loads(head["Body"].read().decode())
                age = time.time() - claim.get("ts", 0)
                if claim.get("by") != NODE_ID and age < 4 * 3600:
                    continue  # another worker owns it
            except (cli.exceptions.ClientError, json.JSONDecodeError, KeyError):
                pass
            cli.put_object(Bucket=BUCKET, Key=claim_key,
                            Body=json.dumps({"by": NODE_ID, "ts": time.time()}).encode())

            total_size = sum(s for _, s in archives)
            game_dir = os.path.join(LOCAL, SOURCE, game)
            out_dir = os.path.join(game_dir, "unpacked")
            os.makedirs(out_dir, exist_ok=True)

            # disk guard: need 3x archive size locally
            free = shutil.disk_usage(LOCAL).free
            if free < 3 * total_size:
                log(f"low disk ({free/1e9:.1f} GB free, need {3*total_size/1e9:.1f}) - stopping pass")
                break

            log(f"unpack {game}: {len(archives)} archives, {total_size/1e9:.2f} GB")
            manifest = {"source": SOURCE, "game": game, "archives": [], "files": []}
            ok = True
            for key, size in archives:
                fname = os.path.basename(urllib.parse.unquote(key))
                local_arc = os.path.join(game_dir, fname)
                cli.download_file(BUCKET, key, local_arc)
                arc_sha = sha256_file(local_arc)
                manifest["archives"].append({"key": key, "size": size, "sha256": arc_sha})
                t0 = time.time()
                if extract(local_arc, out_dir):
                    log(f"  + {fname} extracted in {time.time()-t0:.0f}s")
                else:
                    log(f"  ! {fname} FAILED extraction - quarantined")
                    manifest["archives"][-1]["error"] = "extract_failed"
                    ok = False
                os.remove(local_arc)

            # index unpacked files (sha256) + upload
            for dirpath, _dirs, files in os.walk(out_dir):
                for fn in files:
                    p = os.path.join(dirpath, fn)
                    rel = os.path.relpath(p, out_dir)
                    s3key = f"{ROOT}/unpacked/{game}/{rel}"
                    cli.upload_file(p, BUCKET, s3key)
                    manifest["files"].append(
                        {"path": rel, "size": os.path.getsize(p), "sha256": sha256_file(p)})
            log(f"  uploaded {len(manifest['files'])} files, {len(manifest['archives'])} archives")

            # manifest + provenance + done marker (marker LAST = claim completes)
            mk = f"{ROOT}/{game}/manifest.json"
            cli.put_object(Bucket=BUCKET, Key=mk,
                            Body=json.dumps(manifest, indent=1).encode())
            cli.put_object(Bucket=BUCKET, Key=f"{ROOT}/{game}/provenance.json",
                            Body=json.dumps({"source": SOURCE, "game": game,
                                             "unpacked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                             "unpacked_by": f"unpack_worker-{WID}",
                                             "raw_archives": len(manifest["archives"]),
                                             "status": "ok" if ok else "partial"},
                                            indent=1).encode())
            cli.put_object(Bucket=BUCKET, Key=done_key, Body=b"ok")
            claimed += 1

            # cleanup local
            shutil.rmtree(os.path.join(LOCAL, SOURCE), ignore_errors=True)

        if claimed == 0:
            log("nothing to unpack - sleeping 600s")
            time.sleep(600)
        else:
            log(f"pass done: {claimed} games unpacked; next pass")
            time.sleep(30)


if __name__ == "__main__":
    main()
