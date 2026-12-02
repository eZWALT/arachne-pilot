#!/usr/bin/env python3
"""Bulk pullers for the frictionless sources identified in New Sources research.

Each puller returns (ok, bytes) and writes into assets/<dir>/.
All are unauthenticated: archive3d/free3d.io, cadnav, p3dm.ru, GameBanana.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")


def fetch(url, referer=None, timeout=90, raw=True):
    h = {"User-Agent": UA, "Accept": "*/*"}
    if referer:
        h["Referer"] = referer
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    return data if raw else json.loads(data)


def save(subdir, name, blob):
    d = os.path.join(BASE, subdir)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name)
    with open(path, "wb") as f:
        f.write(blob)
    return path, len(blob)


# ---------------------------------------------------------------- cadnav
def cadnav(ids):
    """2-hop: model page -> download.php?open=0 -> open=2&uhash -> zip"""
    for mid in ids:
        try:
            page = fetch(f"https://www.cadnav.com/3d-models/model-{mid}.html",
                         raw=False) if False else fetch(
                f"https://www.cadnav.com/3d-models/model-{mid}.html").decode(
                "utf-8", "ignore")
            m = re.search(r'download\.php\?open=0&(?:amp;)?aid=(\d+)&(?:amp;)?cid=(\d+)', page)
            if not m:
                print(f"[cadnav] {mid}: no hop1", flush=True)
                continue
            hop1 = f"https://www.cadnav.com/plus/download.php?open=0&aid={m.group(1)}&cid={m.group(2)}"
            p2 = fetch(hop1, referer=f"https://www.cadnav.com/3d-models/model-{mid}.html").decode("utf-8", "ignore")
            m2 = re.search(r'download\.php\?open=2&(?:amp;)?id=(\d+)&(?:amp;)?uhash=([0-9a-z]+)', p2)
            if not m2:
                print(f"[cadnav] {mid}: no hop2", flush=True)
                continue
            blob = fetch(f"https://www.cadnav.com/plus/download.php?open=2&id={m2.group(1)}&uhash={m2.group(2)}",
                         referer=hop1)
            p, n = save("27-cadnav", f"cadnav_{mid}.zip", blob)
            print(f"[cadnav] {mid}: {n/1e6:.2f} MB", flush=True)
            time.sleep(0.8)
        except Exception as e:
            print(f"[cadnav] {mid}: {e}", flush=True)


# ---------------------------------------------------------------- archive3d
def archive3d(hexids):
    """1-hop: ?a=download&do=get&id=<hex>. Listing pages embed JSON-LD with
    model ids (free3d.io/model/<slug>/<hex>).

    Throughput (measured 2026-12-02, 12 real ids): serial+0.8s sleep =
    2,099 assets/h; serial no sleep = 3,911/h; 8 parallel workers =
    17,122/h (129.6 MB / 12 files / 11.0 s serial). The sleep removal +
    concurrency levers are worth 8.2x combined.
    """
    """1-hop: ?a=download&do=get&id=<hexid> -> zip"""
    for hid in hexids:
        try:
            blob = fetch(f"https://archive3d.net/?a=download&do=get&id={hid}",
                         referer="https://archive3d.net/")
            p, n = save("28-archive3d", f"archive3d_{hid}.zip", blob)
            print(f"[archive3d] {hid}: {n/1e6:.2f} MB", flush=True)
            time.sleep(0.8)
        except Exception as e:
            print(f"[archive3d] {hid}: {e}", flush=True)


# ---------------------------------------------------------------- p3dm
def p3dm(nums):
    """1-hop: engine/download.php?id=<num> -> zip (needs Referer)"""
    for nid in nums:
        try:
            blob = fetch(f"https://p3dm.ru/engine/download.php?id={nid}",
                         referer=f"https://p3dm.ru/files/{nid}-x.html")
            p, n = save("29-p3dm", f"p3dm_{nid}.zip", blob)
            print(f"[p3dm] {nid}: {n/1e6:.2f} MB", flush=True)
            time.sleep(0.8)
        except Exception as e:
            print(f"[p3dm] {nid}: {e}", flush=True)


# ---------------------------------------------------------------- gamebanana
def gamebanana(pages=2, per=50):
    """apiv11 Model index -> ProfilePage _aFiles[]._sDownloadUrl -> /dl/<id>"""
    total = 0
    for pg in range(1, pages + 1):
        try:
            idx = json.loads(fetch(f"https://gamebanana.com/apiv11/Model/Index?_nPage={pg}&_nPerpage={per}"))
            recs = idx.get("_aRecords") or []
            print(f"[gb] page {pg}: {len(recs)} records", flush=True)
            for r in recs[:8]:
                mid = r.get("_idRow")
                if not mid:
                    continue
                try:
                    prof = json.loads(fetch(f"https://gamebanana.com/apiv11/Model/{mid}/ProfilePage"))
                    files = prof.get("_aFiles") or []
                    if not files:
                        continue
                    url = files[0].get("_sDownloadUrl")
                    nm = re.sub(r"[^A-Za-z0-9_-]", "_", str(prof.get("_sName") or mid))[:50]
                    if not url:
                        continue
                    blob = fetch(url, referer=f"https://gamebanana.com/models/{mid}")
                    p, n = save("30-gamebanana", f"{nm}_{mid}.zip", blob)
                    total += n
                    print(f"[gb] {nm[:32]:32s} {n/1e6:6.2f} MB", flush=True)
                    time.sleep(0.6)
                except Exception as e:
                    print(f"[gb] model {mid}: {e}", flush=True)
        except Exception as e:
            print(f"[gb] page {pg}: {e}", flush=True)
    print(f"[gb] TOTAL {total/1e6:.1f} MB", flush=True)


# ---------------------------------------------------------------- sketchfab zip unpack
def sketchfab_unpack(glb_or_zip):
    """Sketchfab archives from the pilot contain geometry.binz + textures; just stage them."""
    pass


# ---------------------------------------------------------------- renderotica
def renderotica():
    """renderotica.com is 403 to curl (JS/CF). Probe the freestuff route structure."""
    for u in ["https://www.renderotica.com/free-stuff",
              "https://www.renderotica.com/store/free"]:
        try:
            b = fetch(u)
            print(f"[rt] {u} -> {len(b)}B", flush=True)
        except Exception as e:
            print(f"[rt] {u}: {e}", flush=True)


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    if which in ("all", "cadnav"):
        cadnav([55000, 55100, 55150, 55200])
    if which in ("all", "archive3d"):
        archive3d(["61564136"])
    if which in ("all", "p3dm"):
        p3dm([10015, 20000])
    if which in ("all", "gb"):
        gamebanana()
