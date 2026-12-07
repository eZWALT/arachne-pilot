#!/usr/bin/env python3
"""Arachne lean uploader v4: persistent boto3 uploader with bounded threads.

Replaces per-file `aws s3 cp` spawns (huge process overhead) with ONE process:
- 6 worker threads, each reusing HTTP connections
- uploads a file, deletes it, moves to next (streaming, bounded disk)
- nice -n 19 at launch; skips files younger than 20s (mid-write by harvesters)
- never touches files it fails to upload (retry next pass)
"""
import os
import queue
import sys
import threading
import time

import boto3
from boto3.s3.transfer import TransferConfig

BUCKET = "speridlabs-raw-datasets"
DATA = "/opt/arachne/data"
THREADS = 6
PREFIX_MAP = {
    "workshop_4000": "gmod-workshop",
    "workshop_1840": "sfm-workshop",
    "adams-archive": "adams-archive",
}
SKIP_SUFFIX = (".part", ".tmp")
MIN_AGE_S = 20          # don't read files harvesters may still be writing
LOG_EVERY = 500

stop = threading.Event()
stats = {"files": 0, "bytes": 0, "errs": 0}
stats_lock = threading.Lock()


def s3_key(rel: str) -> str:
    """Map local rel path -> canonical S3 key, STRIPPING the local top dir.

    e.g. workshop_4000/<id>/a.vtf -> vorago/arachne/gmod-workshop/<id>/a.vtf
         sketchfab/<uid>/x.glb    -> vorago/arachne/sketchfab/<uid>/x.glb
    (previously the top dir was kept -> doubled prefixes like
     sketchfab/sketchfab/<uid>/...)
    """
    parts = rel.split("/", 1)
    top, rest = (parts[0], parts[1]) if len(parts) == 2 else (parts[0], "")
    pref = PREFIX_MAP.get(top, top)
    return f"vorago/arachne/{pref}/{rest}" if rest else f"vorago/arachne/{pref}"


def worker(q: "queue.Queue", cli, cfg):
    while not stop.is_set():
        try:
            item = q.get(timeout=5)
        except queue.Empty:
            continue
        if item is None:
            q.task_done()
            break
        path, key, size = item
        try:
            cli.upload_file(path, BUCKET, key, Config=cfg)
            os.remove(path)  # upload OK -> free disk immediately
            with stats_lock:
                stats["files"] += 1
                stats["bytes"] += size
                n = stats["files"]
                if n % LOG_EVERY == 0:
                    print(f"[v4] {n} files uploaded "
                          f"({stats['bytes']/1e9:.2f} GB), errs={stats['errs']}",
                          flush=True)
        except Exception:
            with stats_lock:
                stats["errs"] += 1
        finally:
            q.task_done()


def main():
    cli = boto3.client("s3", region_name="us-east-2")
    cfg = TransferConfig(
        max_concurrency=2,          # per-file: keep memory + CPU tiny
        multipart_threshold=64 * 1024 * 1024,
        max_io_queue=16,
    )
    q: "queue.Queue" = queue.Queue(maxsize=4000)
    threads = []
    for _ in range(THREADS):
        t = threading.Thread(target=worker, args=(q, cli, cfg), daemon=True)
        t.start()
        threads.append(t)
    print(f"[v4] uploader live: {THREADS} threads, scanning {DATA}", flush=True)

    while not stop.is_set():
        now = time.time()
        enq = 0
        # single walk over the whole tree (cheap: local fs)
        for root, _dirs, files in os.walk(DATA):
            if ".staging" in _dirs:
                _dirs.remove(".staging")   # sf_full builds models here; publish
            if ".staging" in root:          # is atomic — never upload partial dirs
                continue
            for fn in files:
                if fn.endswith(SKIP_SUFFIX):
                    continue
                p = os.path.join(root, fn)
                try:
                    st = os.stat(p)
                except OSError:
                    continue  # deleted mid-scan
                if now - st.st_mtime < MIN_AGE_S:
                    continue  # possibly still being written
                rel = os.path.relpath(p, DATA)
                try:
                    q.put((p, s3_key(rel), st.st_size), timeout=10)
                    enq += 1
                except queue.Full:
                    pass  # workers will drain; next pass catches the rest
        q.join()  # wait until this batch fully drained
        # cleanup empty dirs + stale unpack scratch
        for d in ("unpack-a", "unpack-b"):
            ud = os.path.join("/opt/arachne", d)
            if os.path.isdir(ud):
                cutoff = now - 7200
                for root, _dd, ffs in os.walk(ud):
                    for fn in ffs:
                        fp = os.path.join(root, fn)
                        try:
                            if os.path.getmtime(fp) < cutoff:
                                os.remove(fp)
                        except OSError:
                            pass
        with stats_lock:
            s = dict(stats)
        print(f"[v4] pass done: enq={enq} total={s['files']} "
              f"({s['bytes']/1e9:.2f} GB) errs={s['errs']} - sleeping 30s", flush=True)
        time.sleep(30)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        stop.set()
        sys.exit(0)
