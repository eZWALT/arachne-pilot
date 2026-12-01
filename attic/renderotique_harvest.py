#!/usr/bin/env python3
"""Renderotique (affiliate storefront) free-asset sweep -> real archives.

Why this site and not renderotica.com: the Renderotica "free product" pages
only expose a `<sku>_readme.txt` in `gridFiles_v`. The actual package sits
behind an Add-to-Cart -> $0 checkout on the affiliate storefront
(renderotique.com / cgbytes.com). That storefront has an age gate which is
just a POST, and it is fully anonymous — no account needed for free items.

Flow per SKU:
  1. GET /special-pages/age-verification.aspx?redirect=<sku>  (grab VIEWSTATE)
  2. POST btnAgree=ENTER  -> sets session, redirects to the SKU
  3. GET the SKU page, POST __EVENTTARGET=...cartItemSelector$lnkAdd
  4. GET /shopping-cart, POST the checkout button for the $0 total
  5. GET /account/catalog/downloads and pull every GetMetaFile link

Usage:
  python tools/renderotique_harvest.py --pages 3 --max-items 12
"""
from __future__ import annotations

import argparse
import html as H
import json
import os
import re

import requests

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
ROOT = "/Users/ezwalt/SPERIDLABS/ludorum-pb-monitor/arachne-hack-pilot"
OUT = os.path.join(ROOT, "assets/19-renderotica/dl")
SITES = ["https://www.renderotique.com", "https://www.cgbytes.com"]


def hid(name, txt):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(name), txt)
    return H.unescape(m.group(1)) if m else ""


def new_session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                      "Accept": "text/html,application/xhtml+xml"})
    return s


def pass_age_gate(s, base, sku):
    """POST the age gate so the SKU page renders its cart button."""
    red = "/store/sku/" + sku
    url = f"{base}/special-pages/age-verification.aspx?redirect={red}"
    t = s.get(url, timeout=45).text
    vs = hid("__VIEWSTATE", t)
    if "btnAgree" not in t:
        return True
    s.post(url, timeout=45, data={
        "__EVENTTARGET": "", "__EVENTARGUMENT": "",
        "__VIEWSTATE": vs, "lng": "en-us",
        "p$lt$zoneContentBody$AgeConfirmation$btnAgree": "ENTER"})
    return True


def free_skus(s, base, pages):
    """Pass the age gate once, then page the free listing."""
    t = s.get(f"{base}/special-pages/age-verification.aspx?redirect=/store/free-products.aspx",
              timeout=45).text
    if "btnAgree" in t:
        s.post(f"{base}/special-pages/age-verification.aspx?redirect=/store/free-products.aspx",
               timeout=45, data={
                   "__EVENTTARGET": "", "__EVENTARGUMENT": "",
                   "__VIEWSTATE": hid("__VIEWSTATE", t), "lng": "en-us",
                   "p$lt$zoneContentBody$AgeConfirmation$btnAgree": "ENTER"},
               allow_redirects=True)
    seen, out = set(), []
    for pg in range(1, pages + 1):
        u = f"{base}/store/free-products.aspx" + (f"?page={pg}" if pg > 1 else "")
        r = s.get(u, timeout=60)
        ks = re.findall(r'href="(/store/sku/[^"]+)"', r.text)
        new = [k for k in ks if k not in seen]
        if not new:
            break
        seen.update(new)
        out += new
    return out


def add_to_cart(s, base, sku_path):
    t = s.get(base + sku_path, timeout=60).text
    if "cartItemSelector_lnkAdd" not in t:
        return None, "no-cart-button"
    vs = hid("__VIEWSTATE", t)
    ev = hid("__EVENTVALIDATION", t)
    target = re.search(r'id="([^"]*cartItemSelector_lnkAdd)"', t)
    if not target:
        return None, "no-id"
    tgt = target.group(1).replace("_", "$")
    r = s.post(base + sku_path, timeout=60, data={
        "__EVENTTARGET": tgt, "__EVENTARGUMENT": "",
        "__VIEWSTATE": vs, "__EVENTVALIDATION": ev, "lng": "en-us"})
    return r, None


def checkout(s, base):
    t = s.get(base + "/shopping-cart", timeout=60).text
    if "shopping-cart" not in t and "Shopping cart" not in t:
        return None
    # find the checkout / place order button
    btn = re.search(r'<input type="submit" name="([^"]*(?:heckout|laceOrder|Order)[^"]*)"',
                    t, re.I)
    if not btn:
        return t
    vs = hid("__VIEWSTATE", t)
    ev = hid("__EVENTVALIDATION", t)
    return s.post(base + "/shopping-cart", timeout=90, allow_redirects=True, data={
        "__EVENTTARGET": "", "__EVENTARGUMENT": "", "__VIEWSTATE": vs,
        "__EVENTVALIDATION": ev, btn.group(1): "Checkout"})


def downloads(s, base):
    t = s.get(base + "/account/catalog/downloads", timeout=60).text
    return re.findall(
        r'GetMetaFile\.aspx\?fileguid=([0-9a-f-]+)&(?:amp;)?chset=([0-9a-f-]+)'
        r'[^>]*>.*?alt="([^"]+)"', t, re.S)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=3)
    ap.add_argument("--max-items", type=int, default=12)
    a = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    manifest, log = [], []
    for base in SITES:
        s = new_session()
        skus = free_skus(s, base, a.pages)
        print(f"{base}: {len(skus)} free skus", flush=True)
        if not skus:
            continue
        done = 0
        for sku in skus:
            if done >= a.max_items:
                break
            pass_age_gate(s, base, sku.split("/")[-1])
            r, err = add_to_cart(s, base, sku)
            if err:
                print(f"  {sku[-46:]:48s} {err}", flush=True)
                log.append({"site": base, "sku": sku, "err": err})
                continue
            co = checkout(s, base)
            files = downloads(s, base)
            real = [f for f in files
                    if f[2].rsplit(".", 1)[-1].lower() in
                    ("zip", "rar", "7z", "obj", "fbx", "duf", "blend", "dsf")]
            print(f"  {sku[-46:]:48s} cart-ok downloads={len(files)} "
                  f"archives={len(real)}", flush=True)
            for guid, chset, name in real:
                dst = os.path.join(OUT, name.replace(" ", "_"))
                if os.path.exists(dst) and os.path.getsize(dst) > 1000:
                    manifest.append({"site": base, "sku": sku, "file": name,
                                     "path": dst, "bytes": os.path.getsize(dst)})
                    continue
                u = (f"{base}/CMSPages/GetMetaFile.aspx?fileguid={guid}"
                     f"&chset={chset}")
                try:
                    h = s.get(u, timeout=600, stream=True)
                    if h.status_code != 200:
                        print(f"    {name}: HTTP {h.status_code}", flush=True)
                        continue
                    tmp = dst + ".part"
                    n = 0
                    with open(tmp, "wb") as f:
                        for chunk in h.iter_content(1 << 20):
                            f.write(chunk)
                            n += len(chunk)
                    os.replace(tmp, dst)
                    manifest.append({"site": base, "sku": sku, "file": name,
                                     "path": dst, "bytes": n})
                    print(f"    + {name} {n / 1e6:.1f} MB", flush=True)
                except Exception as e:
                    print(f"    {name}: ERR {e}", flush=True)
            done += 1

    json.dump(manifest, open(os.path.join(OUT, "manifest.json"), "w"), indent=1)
    json.dump(log, open(os.path.join(OUT, "log.json"), "w"), indent=1)
    print(f"{len(manifest)} files, "
          f"{sum(m['bytes'] for m in manifest) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
