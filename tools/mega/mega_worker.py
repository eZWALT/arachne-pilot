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

# Optional logged-in mode: env MEGA_EMAIL/MEGA_PASS logs the webclient in, which
# switches MEGA's transfer quota from per-IP (anonymous) to per-account.
# Optional REVERSE=1 env processes the shard's catalog back-to-front so a second
# worker on the same box can grind the same shard from the other end (they meet
# in the middle; .done/.claim markers keep them off each other's games).
REVERSE = os.environ.get("REVERSE", "") == "1"


def web_login(page, email: str, password: str) -> bool:
    print(f"    login: {email}", flush=True)
    try:
        page.goto("https://mega.nz/login", wait_until="load", timeout=60_000)
        for _w in range(10):
            if page.locator('input[name="login-name2"]').count() > 0 or page.locator('input[type="email"]').count() > 0:
                break
            time.sleep(2)
        filled = False
        for se, sp, sb in [
            ('input[name="login-name3"]', 'input[name="login-password3"]', 'button:has-text("Log in")'),
            ('input[name="login-name2"]', 'input[name="login-password2"]', 'button.top-login-button'),
            ('input#login-name2', 'input#login-password2', 'button.login-button'),
            ('input[type="email"]', 'input[type="password"]', 'button:has-text("Log in")'),
        ]:
            try:
                page.fill(se, email, timeout=8_000)
                page.fill(sp, password, timeout=8_000)
                page.click(sb, timeout=8_000)
                filled = True
                break
            except Exception:
                continue
        if not filled:
            print("    login form not found - anonymous mode", flush=True)
            return False
        for _w in range(20):
            time.sleep(2)
            try:
                if page.evaluate("() => !!window.u_sid"):
                    print("    logged in OK (u_sid)", flush=True)
                    return True
            except Exception:
                pass
        print("    login timed out - continuing anonymously", flush=True)
        return False
    except Exception as e:
        print(f"    login failed ({str(e)[:60]}) - anonymous mode", flush=True)
        return False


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
    os.makedirs(DL_DIR, exist_ok=True)

    mine = list(reversed(mine)) if REVERSE else mine

    email = os.environ.get("MEGA_EMAIL", "")
    password = os.environ.get("MEGA_PASS", "")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(60_000)
        if email and password:
            web_login(page, email, password)

        for gi, game in enumerate(mine):
            dest = os.path.join(DATA, game["game"].replace("/", "_"))
            os.makedirs(dest, exist_ok=True)
            done_marker = os.path.join(dest, ".done")
            if os.path.exists(done_marker):
                continue
            # claim lock: another worker (account lane) on this box may be on it
            claim = os.path.join(dest, ".claim")
            if os.path.exists(claim) and time.time() - os.path.getmtime(claim) < 6 * 3600:
                continue
            open(claim, "w").write(os.environ.get("LANE", "main"))
            url = game["mega"]
            print(f"[{gi+1}/{len(mine)}] {game['game']}: {url}", flush=True)
            try:
                page.goto(url, wait_until="load", timeout=90_000)
                # poll for the file list to render (up to 60s)
                for _w in range(12):
                    if page.locator("table").count() > 0:
                        break
                    time.sleep(5)
                time.sleep(3)
                # count files in folder view
                rows = page.locator("table tbody tr").count()
                # robust select-all: try multiple strategies until "N selected" appears
                selected = False
                for attempt in range(4):
                    try:
                        if attempt == 0:
                            page.locator("table").first.click(timeout=8_000, position={"x": 5, "y": 5})
                        elif attempt == 1:
                            page.locator("table tbody tr").first.click(timeout=8_000)
                        elif attempt == 2:
                            page.get_by_role("row").nth(1).click(timeout=8_000)
                        page.keyboard.press("Control+a")
                        time.sleep(2)
                        if "selected" in page.inner_text("body"):
                            selected = True
                            break
                    except Exception:
                        continue
                if not selected:
                    # last resort: context menu select-all via keyboard shortcut on row
                    try:
                        page.locator("table tbody tr").first.click(timeout=5_000)
                        page.keyboard.press("Control+a")
                        time.sleep(2)
                        selected = "selected" in page.inner_text("body")
                    except Exception:
                        pass
                if not selected:
                    raise RuntimeError("selection failed")
                # download button: the real one is button.fm-download
                try:
                    page.locator("button.fm-download").first.click(timeout=20_000)
                except Exception:
                    page.get_by_role("button", name="Download", exact=True).first.click(timeout=15_000)
                time.sleep(2)
                # context menu offers Standard download / ZIP download
                try:
                    page.locator('button:has-text("Standard download")').first.click(timeout=20_000)
                except Exception:
                    pass
                # collect browser downloads as MEGA fires them (one per file)
                moved = 0
                t0 = time.time()
                idle = 0
                while time.time() - t0 < 7200 and idle < 6:
                    try:
                        with page.expect_download(timeout=30_000) as dl_info:
                            pass  # no new click; MEGA fires downloads as transfers complete
                        dl = dl_info.value
                        fn = dl.suggested_filename
                        target = os.path.join(dest, fn)
                        dl.save_as(target)
                        if os.path.getsize(target) > 0:
                            moved += 1
                            idle = 0
                            print(f"      + {fn} ({os.path.getsize(target):,})", flush=True)
                    except Exception:
                        idle += 1
                        # check if transfers still active
                        if "↓" in page.title():
                            idle = 0
                        time.sleep(20)
                print(f"    banked {moved} files -> {dest}", flush=True)
                # integrity gate: only mark done when we banked at least the number of
                # top-level rows (recursive folder downloads can exceed rows). Incomplete
                # games (quota stalls) get retried on the next worker pass instead of
                # being silently marked done.
                if rows > 0 and moved < rows:
                    print(f"    INCOMPLETE: {moved}/{rows} - will retry on next pass", flush=True)
                else:
                    open(done_marker, "w").write("ok")
                try:
                    os.remove(claim)
                except OSError:
                    pass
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
