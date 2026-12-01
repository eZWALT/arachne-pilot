#!/usr/bin/env python3
"""Drive Chrome through a file-host page and capture the real downloaded file.

Usage:
  python3 browser_download.py URL --out DIR [--click CSS] [--wait 60]
                                  [--reload-after 35] [--click2 CSS]

Handles: countdowns, multi-step "free download" pages, and JS-minted links.
Sets Page.setDownloadBehavior so files land in --out. Always reaps Chrome.
"""
import argparse, json, os, re, shutil, signal, subprocess, sys, tempfile, time
import urllib.request

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def reap(port):
    out = subprocess.run(["ps", "-ww", "-eo", "pid,command"],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        if "Google Chrome" in line and f"--remote-debugging-port={port}" in line:
            try:
                os.kill(int(line.split(None, 1)[0]), signal.SIGKILL)
            except Exception:
                pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out", required=True)
    ap.add_argument("--click", default=None)
    ap.add_argument("--click2", default=None)
    ap.add_argument("--wait", type=float, default=90)
    ap.add_argument("--reload-after", type=float, default=None)
    ap.add_argument("--headful", action="store_true")
    a = ap.parse_args()

    dl = os.path.abspath(a.out)
    os.makedirs(dl, exist_ok=True)
    before = set(os.listdir(dl))
    profile = tempfile.mkdtemp(prefix="bdl-")
    port = 9700 + (os.getpid() % 250)
    flags = [CHROME, f"--remote-debugging-port={port}",
             f"--user-data-dir={profile}", "--no-first-run",
             "--no-default-browser-check", "--disable-extensions",
             "--disable-backgrounding-occluded-windows",
             "--disable-renderer-backgrounding",
             "--disable-background-timer-throttling",
             "--use-angle=metal", "--mute-audio",
             "--window-size=1280,900"]
    flags.append("--start-maximized" if a.headful else "--headless=new")
    flags.append("about:blank")
    proc = subprocess.Popen(flags, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        tabs = None
        for _ in range(160):
            try:
                tabs = json.load(urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/json/list", timeout=2))
                if tabs:
                    break
            except Exception:
                pass
            time.sleep(0.25)
        if not tabs:
            print("chrome failed", file=sys.stderr)
            return 2
        import websocket
        page = next((t for t in tabs if t.get("type") == "page"), tabs[0])
        wsu = (page["webSocketDebuggerUrl"]
               .replace("localhost", "127.0.0.1")
               .replace("ws://127.0.0.1/", f"ws://127.0.0.1:{port}/"))
        ws = websocket.create_connection(wsu, timeout=60, max_size=64 << 20)
        i = [0]

        def send(m, p=None):
            i[0] += 1
            ws.send(json.dumps({"id": i[0], "method": m, "params": p or {}}))
            while True:
                r = json.loads(ws.recv())
                if r.get("id") == i[0]:
                    return r

        def ev(expr):
            r = send("Runtime.evaluate", {"expression": expr,
                                          "returnByValue": True,
                                          "awaitPromise": True})
            return r.get("result", {}).get("result", {}).get("value")

        send("Page.enable")
        send("Runtime.enable")
        send("Page.setDownloadBehavior", {"behavior": "allow",
                                          "downloadPath": dl})
        send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        send("Page.navigate", {"url": a.url})
        time.sleep(5)

        if a.click:
            print("click1:", ev(f"""(()=>{{const e=document.querySelector(
                {json.dumps(a.click)}); if(!e) return 'no-el';
                e.click(); return 'ok'}})()"""))
        if a.reload_after:
            time.sleep(a.reload_after)
            print("reload at", a.reload_after)
            send("Page.navigate", {"url": a.url})
            time.sleep(4)
            if a.click2:
                print("click2:", ev(f"""(()=>{{const e=document.querySelector(
                    {json.dumps(a.click2)}); if(!e) return 'no-el';
                    e.click(); return 'ok'}})()"""))

        t0 = time.time()
        got = None
        while time.time() - t0 < a.wait:
            time.sleep(1)
            now = set(os.listdir(dl)) - before
            real = [f for f in now
                    if not f.endswith(".crdownload")
                    and os.path.getsize(os.path.join(dl, f)) > 1024]
            if real:
                got = real
                break
        print("downloaded:", got)
        if not got:
            print("page text:", (ev("document.body.innerText") or "")[:400])
            print("links:", ev("""JSON.stringify([...document.querySelectorAll(
                'a[href]')].map(a=>a.href).filter(h=>/\\.(zip|rar|7z|stl|obj)/i
                .test(h)).slice(0,5))"""))
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
        reap(port)
        time.sleep(0.3)
        shutil.rmtree(profile, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
