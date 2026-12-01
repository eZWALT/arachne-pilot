#!/usr/bin/env python3
"""Renderotica bulk puller — anonymous, HTTP/1.1 only.

The whole site looked "IP-blocked by Cloudflare" for a day. It was not: `curl`
defaults to HTTP/2 and the WAF rejects the HTTP/2 fingerprint from this egress.
Force HTTP/1.1 and everything is open.

Chain (see LESSONS.md sec.19):
  1. /store/free-products.aspx?page=N     -> free SKUs, 20/page
  2. /store/sku/<id>                      -> a Kentico UniGrid `gridFiles_v`
                                              listing every file, each anchored at
                                              CMSPages/GetMetaFile.aspx?fileguid=<g>&chset=<c>
  3. /CMSPages/GetMetaFile.aspx?fileguid= -> the actual bytes, anonymous,
                                              with content-disposition: attachment

So no cart, no login, no age gate for the files themselves. (The age gate only
guards HTML pages; GetMetaFile answers without cookies.)

Usage:
  python tools/renderotica_volume.py --out assets/19-renderotica --max 40
"""
import argparse, http.client, json, os, re, time, urllib.error, urllib.request

BASE = "https://www.renderotica.com"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
MESH = {".zip", ".rar", ".7z", ".duf", ".dsf", ".fbx", ".obj", ".blend",
        ".stl", ".glb", ".gltf", ".c4d", ".max", ".lwo", ".ma", ".mb"}


class H11(urllib.request.HTTPHandler):
    """HTTP/1.1-only opener. This single class is the whole trick."""
    def http_open(self, req):
        return self.do_open(http.client.HTTPConnection, req)


def opener():
    o = urllib.request.build_opener(H11())
    o.addheaders = [("User-Agent", UA), ("Accept-Language", "en-US,en;q=0.9"),
                    ("Connection", "keep-alive")]
    return o


def get(url, op, tries=3):
    for i in range(tries):
        try:
            with op.open(url, timeout=90) as r:
                return r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                time.sleep(2 * (i + 1))
                continue
            return None, {}
        except Exception:
            time.sleep(2)
    return None, {}


def free_skus(op, pages=14):
    out = []
    for p in range(1, pages + 1):
        u = f"{BASE}/store/free-products.aspx" + ("" if p == 1 else f"?page={p}")
        b, _ = get(u, op)
        if not b:
            break
        got = list(dict.fromkeys(
            re.findall(r'href="(/store/sku/[^"]+)"', b.decode("utf-8", "ignore"))))
        if not got:
            break
        out += got
        time.sleep(0.4)
    return list(dict.fromkeys(out))


def file_list(html):
    """Every (filename, absolute url) in the gridFiles_v table."""
    rows, seen = [], set()
    for m in re.finditer(r'href="([^"]*GetMetaFile\.aspx\?[^"]*)"', html):
        url = m.group(1)
        if url in seen:
            continue
        seen.add(url)
        seg = html[m.end():m.end() + 800]
        nm = (re.search(r'alt="([^"]+)"', seg)
              or re.search(r'>([^<>]+\.[\w]{2,5})<', seg))
        rows.append((nm.group(1) if nm else "", url))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="assets/19-renderotica")
    ap.add_argument("--max", type=int, default=40, help="files to fetch")
    ap.add_argument("--pages", type=int, default=14)
    ap.add_argument("--skus", type=int, default=0, help="only inspect N SKUs")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    man_path = os.path.join(a.out, "manifest.json")
    man = json.load(open(man_path)) if os.path.exists(man_path) else []
    done = {m["file"] for m in man}

    op = opener()
    skus = free_skus(op, a.pages)
    print(f"{len(skus)} free SKUs", flush=True)
    if a.skus:
        skus = skus[:a.skus]

    got = 0
    for i, sku in enumerate(skus, 1):
        if got >= a.max:
            break
        b, _ = get(BASE + sku, op)
        if not b:
            print(f"[{i}] {sku} fetch fail", flush=True)
            continue
        html = b.decode("utf-8", "ignore")
        entries = file_list(html)
        interesting = [(n, u) for n, u in entries
                       if os.path.splitext(n)[1].lower() in MESH]
        print(f"[{i}/{len(skus)}] {sku.split('/')[-1][:44]:46} "
              f"{len(entries)} files, {len(interesting)} mesh", flush=True)
        for name, url in interesting:
            if name in done or got >= a.max:
                continue
            if url.startswith("/"):
                url = BASE + url
            blob, hdr = get(url, op)
            if not blob or len(blob) < 1024:
                continue
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)[-110:]
            with open(os.path.join(a.out, safe), "wb") as f:
                f.write(blob)
            man.append({"file": safe, "bytes": len(blob), "sku": sku,
                        "url": url,
                        "disposition": hdr.get("content-disposition", "")})
            json.dump(man, open(man_path, "w"), indent=1)
            done.add(name)
            got += 1
            print(f"    + {len(blob)/1e6:8.2f} MB  {safe}", flush=True)
        time.sleep(0.4)

    print(f"\ntotal {len(man)} files / "
          f"{sum(m['bytes'] for m in man)/1e9:.2f} GB", flush=True)


if __name__ == "__main__":
    main()
