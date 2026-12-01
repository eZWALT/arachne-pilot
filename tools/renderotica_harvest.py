#!/usr/bin/env python3
"""Renderotica: logged-in sweep of every free SKU, download anything with a real
archive attached (zip/rar/7z). Free SKUs mostly expose only a readme in
`gridFiles_v`; the archive lives on the affiliate store, so we bank whatever
is actually served and report the rest.
"""
import html as H
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "https://www.renderotica.com"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
OUT = "/Users/ezwalt/SPERIDLABS/ludorum-pb-monitor/arachne-hack-pilot/assets/19-renderotica/dl"
ARCH = ("zip", "rar", "7z", "obj", "fbx", "duf", "dsf", "blend", "stl", "max")


def login():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    t = s.get(BASE + "/login.aspx", timeout=40).text

    def hid(n, txt):
        m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(n), txt)
        return H.unescape(m.group(1)) if m else ""

    P = ("p$lt$zoneContent$pageplaceholder$p$lt$zoneContentBody"
         "$CGBytesLogonForm$Login1$")
    s.post(BASE + "/login.aspx", timeout=40, data={
        "__EVENTTARGET": "", "__EVENTARGUMENT": "",
        "__VIEWSTATE": hid("__VIEWSTATE", t),
        "__VIEWSTATEGENERATOR": hid("__VIEWSTATEGENERATOR", t),
        "lng": "en-us", P + "UserName": "arachne420ro",
        P + "Password": "Arachne#2026!Ro", P + "LoginButton": "Log on",
        P + "hdnCaptchaToken": ""}, allow_redirects=True)
    r = s.get(BASE + "/account/catalog/downloads", timeout=40)
    ok = re.search(r"log\s*out", r.text, re.I) is not None
    print("login:", "OK" if ok else "FAILED", r.status_code, flush=True)
    return s if ok else None


def free_skus(s):
    seen, out = set(), []
    for pg in range(1, 15):
        r = s.get(f"{BASE}/store/free-products.aspx?page={pg}", timeout=60)
        ks = re.findall(r'href="(/store/sku/[^"]+)"', r.text)
        new = [k for k in ks if k not in seen]
        if not new:
            break
        seen.update(new)
        out += new
    return out


def files_for(s, sku):
    try:
        r = s.get(BASE + sku, timeout=60)
    except Exception as e:
        return sku, [], str(e)
    p = r.text
    i = p.find("gridFiles_v")
    if i < 0:
        return sku, [], "no-grid"
    seg = p[i:i + 40000]
    hits = re.findall(
        r'GetMetaFile\.aspx\?fileguid=([0-9a-f-]+)&(?:amp;)?chset=([0-9a-f-]+)'
        r'[^>]*>.*?alt="([^"]*)"', seg, re.S)
    return sku, [(g, c, H.unescape(n)) for g, c, n in hits], None


def main():
    os.makedirs(OUT, exist_ok=True)
    s = login()
    if not s:
        sys.exit(1)
    skus = free_skus(s)
    print(f"{len(skus)} free skus", flush=True)

    with ThreadPoolExecutor(max_workers=6) as ex:
        res = list(ex.map(lambda k: files_for(s, k), skus))

    arch, readme_only = [], 0
    for sku, files, err in res:
        real = [f for f in files if f[2].rsplit(".", 1)[-1].lower() in ARCH]
        if real:
            arch.append((sku, real))
        elif files:
            readme_only += 1
    print(f"{len(arch)} SKUs serve a real archive · {readme_only} readme-only",
          flush=True)

    manifest = []
    for sku, files in arch:
        for guid, chset, name in files:
            dst = os.path.join(OUT, name.replace(" ", "_"))
            if os.path.exists(dst) and os.path.getsize(dst) > 1000:
                manifest.append({"sku": sku, "file": name, "path": dst,
                                 "bytes": os.path.getsize(dst), "cached": True})
                continue
            u = (f"{BASE}/CMSPages/GetMetaFile.aspx?fileguid={guid}"
                 f"&chset={chset}")
            try:
                h = s.get(u, timeout=300, stream=True)
                if h.status_code != 200:
                    print(f"  {name}: HTTP {h.status_code}", flush=True)
                    continue
                tmp = dst + ".part"
                n = 0
                with open(tmp, "wb") as f:
                    for chunk in h.iter_content(1 << 20):
                        f.write(chunk)
                        n += len(chunk)
                os.replace(tmp, dst)
                manifest.append({"sku": sku, "file": name, "path": dst,
                                 "bytes": n})
                print(f"  + {name} {n / 1e6:.1f} MB", flush=True)
            except Exception as e:
                print(f"  {name}: ERR {e}", flush=True)

    json.dump(manifest, open(os.path.join(OUT, "manifest.json"), "w"), indent=1)
    tot = sum(m["bytes"] for m in manifest)
    print(f"done: {len(manifest)} files, {tot / 1e6:.1f} MB -> {OUT}")


if __name__ == "__main__":
    main()
