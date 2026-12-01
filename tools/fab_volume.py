#!/usr/bin/env python3
"""Fab (fab.com) volume probe — enumerates free 3D listings and pulls meshes.

Uses the open JSON API (no auth):
  GET /i/listings/search?q=<term>&limit=24
  GET /i/listings/<uid>/asset-formats/<fmt>          -> filenames + uids
  GET /i/listings/<uid>/asset-formats/<fmt>/files/<fileId>/download-info
                                                     -> Epic CDN url

Usage:
  python3 fab_volume.py --out assets/09-fab/volume
                       [--terms "free,sword,chair"] [--max 40]
                       [--max-bytes 2500000000]
"""
import argparse, json, os, re, sys, time, urllib.parse, urllib.request

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36")
BASE = "https://www.fab.com"
# Prefer these in order: small containers first, then bigger sources.
FMT_ORDER = ["gltf", "glb", "fbx", "obj", "usdz", "blender", "converted-files"]


def get(url, timeout=60):
    req = urllib.request.Request(url, headers={
        "user-agent": UA, "accept": "application/json",
        "referer": BASE + "/", })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def jget(url, **kw):
    try:
        return json.loads(get(url, **kw))
    except Exception as e:
        print(f"  ! {type(e).__name__} {url[:90]}", flush=True)
        return None


def search(term, limit=24):
    q = urllib.parse.quote(term)
    d = jget(f"{BASE}/i/listings/search?q={q}&limit={limit}")
    return (d or {}).get("results") or []


def search_paged(term, pages=8, limit=24, free_only=True):
    """Walk the cursor API. One term yields far more than the first 24."""
    q = urllib.parse.quote(term)
    url = f"{BASE}/i/listings/search?q={q}&limit={limit}"
    out, seen_ids = [], set()
    for _ in range(pages):
        d = jget(url)
        if not d:
            break
        for r in (d.get("results") or []):
            uid = r.get("uid")
            if uid and uid not in seen_ids:
                seen_ids.add(uid)
                if not free_only or r.get("isFree"):
                    out.append(r)
        url = d.get("next")
        if not url:
            break
        time.sleep(0.15)
    return out


def formats(uid):
    d = jget(f"{BASE}/i/listings/{uid}")
    if not d:
        return []
    return [f["assetFormatType"]["code"] for f in d.get("assetFormats", [])]


def files(uid, fmt):
    d = jget(f"{BASE}/i/listings/{uid}/asset-formats/{fmt}")
    return (d or {}).get("files") or []


def dl_url(uid, fmt, fid):
    d = jget(f"{BASE}/i/listings/{uid}/asset-formats/{fmt}"
             f"/files/{fid}/download-info")
    try:
        return d["downloadInfo"][0]["downloadUrl"]
    except Exception:
        return None


def fetch(url, dest, cap=None):
    req = urllib.request.Request(url, headers={"user-agent": UA})
    tmp = dest + ".part"
    with urllib.request.urlopen(req, timeout=180) as r, open(tmp, "wb") as f:
        total, n = 0, 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            total += len(b)
            n += 1
            if cap and total >= cap:
                break
    os.replace(tmp, dest)
    return os.path.getsize(dest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="assets/09-fab/volume")
    ap.add_argument("--terms", default=(
        "free,sword,chair,car,tree,rock,gun,robot,house,cat,dog,"
        "character,furniture,weapon,helmet,plant,skull,crate,barrel,building"))
    ap.add_argument("--max", type=int, default=40)
    ap.add_argument("--max-bytes", type=int, default=2_500_000_000)
    ap.add_argument("--cap-per-file", type=int, default=200_000_000)
    ap.add_argument("--pages", type=int, default=6,
                    help="cursor pages to walk per term (24 listings each)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    manifest = []
    mpath = os.path.join(a.out, "manifest.json")
    if os.path.exists(mpath):
        manifest = json.load(open(mpath))
    have = {m["uid"] for m in manifest}
    total = sum(m.get("bytes", 0) for m in manifest)
    print(f"start: {len(manifest)} files, {total/1e6:.1f} MB", flush=True)

    seen = set(have)
    for term in [t.strip() for t in a.terms.split(",") if t.strip()]:
        if len(manifest) >= a.max or total >= a.max_bytes:
            break
        free = search_paged(term, pages=a.pages)
        print(f"[{term}] {len(free)} free listings (walked {a.pages} pages)",
              flush=True)
        for r in free:
            if len(manifest) >= a.max or total >= a.max_bytes:
                break
            uid, title = r.get("uid"), (r.get("title") or "untitled")
            if not uid or uid in seen:
                continue
            fmts = formats(uid)
            pick = next((f for f in FMT_ORDER if f in fmts), None)
            if not pick:
                continue
            fl = files(uid, pick)
            if not fl:
                continue
            best = min(fl, key=lambda f: f.get("size") or 1 << 62)
            size = best.get("size") or 0
            if size > a.cap_per_file:
                continue
            url = dl_url(uid, pick, best["uid"])
            if not url:
                continue
            safe = re.sub(r"[^A-Za-z0-9._-]+", "_", title)[:60]
            ext = os.path.splitext(best.get("name") or "")[1] or ".bin"
            dest = os.path.join(a.out, f"{safe}_{uid[:8]}{ext}")
            if os.path.exists(dest):
                seen.add(uid)
                continue
            try:
                got = fetch(url, dest)
            except Exception as e:
                print(f"  x {title[:34]} {type(e).__name__}", flush=True)
                continue
            if got < 1024:
                os.remove(dest)
                continue
            # .gltf downloads need their companions: Fab serves the JSON and
            # the .bin/.textures as separate files. Without them the gltf parses
            # but has zero vertices (silent, "no faces" downstream).
            if dest.endswith(".gltf"):
                try:
                    j = json.load(open(dest))
                    for b in j.get("buffers", []) + j.get("images", []):
                        u = b.get("uri") or ""
                        if not u or u.startswith("data:"):
                            continue
                        cp = os.path.join(os.path.dirname(dest), u)
                        if not os.path.exists(cp):
                            base = url.rsplit("/", 1)[0]
                            fetch(f"{base}/{u}", cp)
                except Exception:
                    pass
            manifest.append({"uid": uid, "title": title, "format": pick,
                             "file": os.path.basename(dest), "bytes": got,
                             "verts": best.get("vertexCount"),
                             "faces": best.get("faceCount"),
                             "license": [l.get("name") for l in
                                         (r.get("licenses") or [])]})
            seen.add(uid)
            total += got
            print(f"  + {got/1e6:7.2f}MB {pick:<12} {title[:44]}"
                  f"  [{len(manifest)} files / {total/1e6:.1f} MB]", flush=True)
            json.dump(manifest, open(mpath, "w"), indent=1)
            time.sleep(0.2)

    json.dump(manifest, open(mpath, "w"), indent=1)
    print(f"\nDONE {len(manifest)} files, {total/1e6:.1f} MB -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
