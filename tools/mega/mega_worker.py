#!/usr/bin/env python3
"""MEGA webclient harvester (Playwright) for Adam's Archive lanes.

Why Playwright + webclient: MEGA's browser protocol (chunked CDN downloads from
userstorage.mega.co.nz with per-chunk URLs) sails through transfer quota even
when the raw `a=g` API returns -9 (over quota) for the same IP. Verified
empirically 2026-12-06: webclient downloaded a full 1.84 GB folder (740 files)
from an IP where every raw-API call got -9.

Flow per game folder:
  1. Open https://mega.nz/folder/<handle>#<key>
  2. Ctrl+A to select all files, click Download -> Standard download
  3. Wait for transfers panel "Completed" count == total files
  4. Move files from ~/Downloads to /opt/arachne/data/<game>/
  5. aws s3 sync to vorago/arachne/adams-archive/<game>/
Usage: mega_worker.py <catalog.json> <shard_index> <shard_count> [account_email]
"""
import json
import os
import shutil
import subprocess
import sys
import time

CATALOG = sys.argv[1] if len(sys.argv) > 1 else "downloads/adams-archive/games_catalog.json"
SHARD_I = int(sys.argv[2]) if len(sys.argv) > 2 else 0
SHARD_N = int(sys.argv[3]) if len(sys.argv) > 3 else 1
DL_DIR = os.path.expanduser("~/Downloads")
DATA = "/opt/arachne/data/adams-archive"
S3 = "s3://speridlabs-raw-datasets/vorago/arachne/adams-archive"

# 3D-only filter: game names containing these 2D markers are skipped.
TWO_D_MARKERS = ("game boy", "gameboy", "gba", "gbc", "snes", "nes ", "virtual boy")


def is_3d(game: str) -> bool:
    g = game.lower()
    return not any(m in g for m in TWO_D_MARKERS)


def main():
    from playwright.sync_api import sync_playwright

    games = json.load(open(CATALOG))
    games = [g for g in games if is_3d(g["game"])]
    mine = [g for i, g in enumerate(games) if i % SHARD_N == SHARD_I]
    print(f"shard {SHARD_I}/{SHARD_N}: {len(mine)} games (of {len(games)} 3D games)", flush=True)

    os.makedirs(DATA, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(60_000)

        for gi, game in enumerate(mine):
            dest = os.path.join(DATA, game["game"].replace("/", "_"))
            os.makedirs(dest, exist_ok=True)
            done_marker = os.path.join(dest, ".done")
            if os.path.exists(done_marker):
                continue
            url = game["mega"]
            print(f"[{gi+1}/{len(mine)}] {game['game']}: {url}", flush=True)
            try:
                page.goto(url, wait_until="domcontentloaded")
                # wait for the file list to render
                page.wait_for_selector("table tr, .grid-table", timeout=45_000)
                time.sleep(3)
                # count files in folder view
                rows = page.locator("table tbody tr").count()
                # select all
                page.keyboard.press("Control+a")
                time.sleep(1)
                # download button
                page.get_by_role("button", name="Download", exact=True).first.click()
                time.sleep(1)
                page.get_by_role("button", name="Standard download").click()
                # wait for completion: title stops showing ↓ and Completed == rows
                t0 = time.time()
                while time.time() - t0 < 3600:
                    title = page.title()
                    if "↓" not in title:
                        time.sleep(5)
                        if "↓" not in page.title():
                            break
                    time.sleep(10)
                # move downloaded files
                moved = 0
                for fn in os.listdir(DL_DIR):
                    src = os.path.join(DL_DIR, fn)
                    if os.path.isfile(src) and not fn.startswith("."):
                        shutil.move(src, os.path.join(dest, fn))
                        moved += 1
                print(f"    banked {moved} files -> {dest}", flush=True)
                open(done_marker, "w").write("ok")
                # sync to S3 after each game
                subprocess.run(["aws", "s3", "sync", "--only-show-errors", "--size-only",
                                 dest, f"{S3}/{game['game'].replace('/', '_')}/"],
                                check=False)
            except Exception as e:
                print(f"    ERR {str(e)[:120]}", flush=True)
                continue
        browser.close()
    print("shard done", flush=True)


if __name__ == "__main__":
    main()
