#!/usr/bin/env python3
"""Steam Workshop GMA harvester for ARACHNE-HACK (Lane 2).

Chain: browse HTML (id enumeration, no key) -> legacy API file_url (no key)
-> LZMA download -> GMA extract -> keep model files (mdl/vtx/vvd/vtf/obj...).

Enumeration: https://steamcommunity.com/workshop/browse/?appid=<id>&...
  30 items/page, ?p=N pages. Sorts: totaluniquesubscribers (most popular
  first — best quality signal), textsearch etc.
Details: POST ISteamRemoteStorage/GetPublishedFileDetails/v1/ (batch 100).

Usage:
  harvest.py <appid> <outdir> [--pages N] [--search TXT] [--max N]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gma_extract import load_gma, extract  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (arachne)"}


def browse_ids(appid: int, page: int, sort="totaluniquesubscribers",
              search="", retries: int = 3) -> list[str]:
    params = {
        "appid": appid,
        "browsesort": sort,
        "section": "readytouseitems",
        "actualsort": sort,
        "p": page,
    }
    if search:
        params["searchtext"] = search
    url = ("https://steamcommunity.com/workshop/browse/?"
           + urllib.parse.urlencode(params))
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                html = r.read().decode("utf-8", "replace")
            return sorted(set(re.findall(r"filedetails/\?id=(\d+)", html)))
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(2 * (attempt + 1))
    raise last_err if last_err else RuntimeError("browse failed")


def file_details(ids: list[str]) -> list[dict]:
    data = {"itemcount": len(ids)}
    for i, fid in enumerate(ids):
        data[f"publishedfileids[{i}]"] = fid
    req = urllib.request.Request(
        "https://api.steampowered.com/ISteamRemoteStorage/"
        "GetPublishedFileDetails/v1/",
        data=urllib.parse.urlencode(data).encode(), headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read())
    return d["response"]["publishedfiledetails"]


def download(url: str, dest: str, retries: int = 3) -> int:
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            n = 0
            tmp = dest + f".{os.getpid()}.{attempt}.part"
            with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    n += len(chunk)
                    f.write(chunk)
            os.replace(tmp, dest)
            return n
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(2 * (attempt + 1))
    raise last_err if last_err else RuntimeError("download failed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("appid", type=int)
    ap.add_argument("outdir")
    ap.add_argument("--pages", type=int, default=1)
    ap.add_argument("--search", default="")
    ap.add_argument("--max", type=int, default=100)
    ap.add_argument("--keep-gma", action="store_true",
                    help="keep raw .gma too (default: extract, drop gma)")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    state_path = os.path.join(args.outdir, "_state.jsonl")
    done_ids = set()
    if os.path.exists(state_path):
        with open(state_path) as f:
            done_ids = {json.loads(l)["id"] for l in f if l.strip()}

    got = 0
    for page in range(1, args.pages + 1):
        if got >= args.max:
            break
        try:
            ids = browse_ids(args.appid, page, search=args.search)
        except Exception as e:  # noqa: BLE001
            print(f"! page {page} failed after retries: {e}")
            continue
        ids = [i for i in ids if i not in done_ids]
        if not ids:
            continue
        for det in file_details(ids):
            if got >= args.max:
                break
            fid = det["publishedfileid"]
            url = det.get("file_url", "")
            title = det.get("title", str(fid))[:60]
            if not url:
                print(f"skip {fid} (no url — needs login?) {title}")
                continue
            safe = re.sub(r"\W+", "_", title)[:50] or str(fid)
            gma_path = os.path.join(args.outdir, f"{fid}__{safe}.gma")
            try:
                n = download(url, gma_path)
                from gma_extract import sniff
                kind = sniff(gma_path)
                ext_dir = os.path.join(args.outdir, "extracted", str(fid))
                files = extract(gma_path, ext_dir) if not args.keep_gma else []
                if kind == "zip":
                    # ZIP container: members extracted; state n_files from disk
                    n_files = len(files)
                    is_model = any("/models/" in p or p.endswith(".mdl")
                                   for p in files)
                    if not args.keep_gma:
                        os.unlink(gma_path)
                    with open(state_path, "a") as sf:
                        sf.write(json.dumps({
                            "id": fid, "title": title, "size": n,
                            "n_files": n_files, "type": "model" if is_model
                            else "other", "container": "zip",
                            "subscribers": det.get("subscriptions", 0),
                        }, ensure_ascii=False) + "\n")
                    done_ids.add(fid)
                    got += 1
                    print(f"+ {fid} {title} ({n:,} B, zip {n_files} files)")
                    time.sleep(0.5)
                    continue
                meta, raw, _ = load_gma(gma_path)
                ext_dir = os.path.join(args.outdir, "extracted", str(fid))
                files = extract(gma_path, ext_dir) if not args.keep_gma else []
                if not args.keep_gma:
                    os.unlink(gma_path)
                with open(state_path, "a") as sf:
                    sf.write(json.dumps({
                        "id": fid, "title": title, "size": n,
                        "n_files": len(meta["files"]),
                        "type": "model" if any(
                            f["name"].startswith("models/") for f in
                            meta["files"]) else "other",
                        "subscribers": det.get("subscriptions", 0),
                    }, ensure_ascii=False) + "\n")
                done_ids.add(fid)
                got += 1
                print(f"+ {fid} {title} ({n:,} B, "
                      f"{len(meta['files'])} files)")
            except Exception as e:
                print(f"! {fid} {title}: {e}")
            time.sleep(0.5)
        time.sleep(1.0)
    print(f"harvested {got} items -> {args.outdir}")


if __name__ == "__main__":
    main()
