#!/usr/bin/env python3
"""Hyper3D / Rodin bulk puller.

Two-phase because the geometry signature is minted by the public viewer:

  phase 1  api.hyper3d.com/api/task/list_Rodin/Featured  (no auth, 258 tasks)
           -> task_uuid list, paginated
  phase 2  for each uuid, load hyper3d.ai/workspace/rodin/<uuid> in headless
           Chrome, sniff for the signed texture_refine/model.glb URL, curl it.

Phase 2 is the expensive step (~8-12 s/task) because it needs a real browser,
so this tool is built to be resumable: it reads its own manifest and skips
anything already downloaded.

Usage:
  python tools/hyper3d_volume.py --out assets/11-hyper3d --limit 40
"""
import argparse, json, os, re, subprocess, sys, urllib.request

API = "https://api.hyper3d.com/api"
VIEW = "https://hyper3d.ai/workspace/rodin"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def jget(url):
    req = urllib.request.Request(url, headers={
        "accept": "application/json",
        "referer": "https://hyper3d.ai/",
        "origin": "https://hyper3d.ai",
        "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
    })
    with urllib.request.urlopen(req, timeout=45) as r:
        body = r.read()
    return json.loads(body) if body else {}


def list_tasks(pages=20, limit=16):
    """Walk the featured gallery. user_uuid must be present and EMPTY."""
    seen, out = set(), []
    for page in range(1, pages + 1):
        url = (f"{API}/task/list_Rodin/Featured?user_uuid=&page={page}"
               f"&limit={limit}")
        try:
            d = jget(url)
        except Exception as e:
            print(f"  ! page {page}: {e}", flush=True)
            break
        rows = d.get("data") or []
        if not rows:
            break
        new = 0
        for r in rows:
            u = r.get("task_uuid")
            if u and u not in seen:
                seen.add(u)
                out.append(r)
                new += 1
        tot = (d.get("pagination") or {}).get("total_pages")
        if new == 0 or (tot and page >= tot):
            break
    return out


SLUG = re.compile(r"[^a-z0-9]+")


def slug(s, n=40):
    s = SLUG.sub("-", (s or "model").lower()).strip("-")
    return s[:n] or "model"


def signed_glb(task_uuid, tmpdir, wait=26):
    """Load the public viewer headless and pull the signed model.glb URL."""
    out = os.path.join(tmpdir, task_uuid[:8])
    cmd = [sys.executable, os.path.join(HERE, "cdp_sniff.py"),
           f"{VIEW}/{task_uuid}", "--wait", str(wait), "--out", out,
           "--grep", r"file\.hyper3d\.com"]
    try:
        subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=wait + 90)
    except subprocess.TimeoutExpired:
        return None
    req = os.path.join(out, "requests.txt")
    if not os.path.exists(req):
        return None
    for line in open(req, errors="ignore"):
        m = re.search(r"(https://file\.hyper3d\.com/\S*model\.glb\?\S+)", line)
        if m:
            return m.group(1)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="assets/11-hyper3d")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--pages", type=int, default=20)
    ap.add_argument("--wait", type=int, default=26)
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    man_path = os.path.join(a.out, "manifest.json")
    manifest = (json.load(open(man_path)) if os.path.exists(man_path) else [])
    done = {m["task_uuid"] for m in manifest}
    tmpdir = "/tmp/h3sniff"
    os.makedirs(tmpdir, exist_ok=True)

    tasks = list_tasks(pages=a.pages)
    print(f"gallery: {len(tasks)} tasks, {len(done)} already banked", flush=True)

    todo = [t for t in tasks if t.get("task_uuid") not in done][:a.limit]
    for i, t in enumerate(todo, 1):
        uid = t["task_uuid"]
        print(f"[{i}/{len(todo)}] {uid[:8]} {slug(t.get('prompt'))}",
              flush=True)
        url = signed_glb(uid, tmpdir, wait=a.wait)
        if not url:
            print("   - no model.glb in viewer traffic", flush=True)
            continue
        name = f"hyper3d-{slug(t.get('prompt'))}-{uid[:8]}.glb"
        dest = os.path.join(a.out, name)
        req = urllib.request.Request(url, headers={"user-agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                blob = r.read()
        except Exception as e:
            print(f"   ! download: {e}", flush=True)
            continue
        if not blob.startswith(b"glTF"):
            print(f"   ! not glTF ({blob[:16]!r})", flush=True)
            continue
        open(dest, "wb").write(blob)
        manifest.append({"task_uuid": uid, "file": name, "bytes": len(blob),
                         "prompt": t.get("prompt"),
                         "author": (t.get("author") or {}).get("username"),
                         "time": t.get("time")})
        json.dump(manifest, open(man_path, "w"), indent=1)
        print(f"   + {len(blob)/1e6:.2f}MB  {name}", flush=True)

    gb = sum(m["bytes"] for m in manifest) / 1e9
    print(f"total: {len(manifest)} files / {gb:.2f} GB", flush=True)


if __name__ == "__main__":
    main()
