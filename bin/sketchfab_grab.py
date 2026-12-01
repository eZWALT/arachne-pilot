#!/usr/bin/env python3
"""Sketchfab no-login asset extractor (ARACHNE-HACK pilot).

Recipe: the /models/<uid>/embed HTML contains a JSON blob listing ALL
viewer files (geometry file.binz, animations .bin.gz, textures jpeg/png).
Fetch each with Referer: https://sketchfab.com/ — no API key, no login.

Usage: sketchfab_grab.py <model_uid_or_page_url> <output_dir>
"""
import html as htmlmod
import os
import re
import sys
import urllib.request

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"


def fetch(url: str, referer: str = "https://sketchfab.com/") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": referer})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main() -> None:
    src, out = sys.argv[1], sys.argv[2]
    m = re.search(r"([0-9a-f]{32})", src)
    if not m:
        sys.exit("no 32-hex uid found in arg")
    uid = m.group(1)

    page = fetch(f"https://sketchfab.com/models/{uid}/embed").decode("utf-8", "ignore")
    page = htmlmod.unescape(page)
    urls = sorted(set(re.findall(rf"https://media\.sketchfab\.com/models/{uid}/[^\s\"&#]+", page)))

    os.makedirs(out, exist_ok=True)
    counts = {}
    for u in urls:
        seg = re.sub(rf".*/models/{uid}/[^/]+/", "", u)
        sub = "geometry" if seg.startswith("files/") else "animations" if seg.startswith("animations/") else "textures" if seg.startswith("textures/") else None
        if not sub:
            continue
        d = os.path.join(out, sub)
        os.makedirs(d, exist_ok=True)
        fn = os.path.basename(u)
        try:
            data = fetch(u)
            with open(os.path.join(d, fn), "wb") as f:
                f.write(data)
            counts[sub] = counts.get(sub, 0) + 1
        except Exception as e:
            print(f"FAIL {u}: {e}", file=sys.stderr)
    print(f"uid={uid} saved={counts} out={out}")


if __name__ == "__main__":
    main()
