#!/usr/bin/env python3
"""Run a scripted sequence in a real Chrome page over CDP.

Useful for sites where curl is silently rejected (hidden honeypot fields,
JS-set tokens, session cookies). Each step is a JS expression.

Usage:
  python3 cdp_script.py --url URL --out DIR --steps steps.json [--wait 8]

steps.json: [{"js": "..."}, {"wait": 2}, {"js": "...", "print": "label"}]
"""
import argparse, json, os, shutil, signal, subprocess, sys, tempfile, time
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
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", required=True)
    ap.add_argument("--wait", type=float, default=6)
    ap.add_argument("--headful", action="store_true",
                    help="real window (needed for Cloudflare Turnstile / "
                         "render-sensitive widgets)")
    ap.add_argument("--profile", default=None,
                    help="reuse a persistent user-data-dir (keeps cookies)")
    ap.add_argument("--keep-profile", action="store_true",
                    help="do not delete the temp profile on exit")
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    steps = json.load(open(a.steps))
    if a.profile:
        os.makedirs(a.profile, exist_ok=True)
        profile = a.profile
    else:
        profile = tempfile.mkdtemp(prefix="cdpsc-")
    port = 9880 + (os.getpid() % 200)
    flags = [CHROME, f"--remote-debugging-port={port}",
             f"--user-data-dir={profile}", "--no-first-run",
             "--no-default-browser-check", "--disable-extensions",
             "--disable-backgrounding-occluded-windows",
             "--disable-renderer-backgrounding",
             "--disable-background-timer-throttling",
             "--use-angle=metal", "--mute-audio",
             "--window-size=1280,960",
             *(["--start-maximized"] if a.headful else ["--headless=new"]),
             "about:blank"]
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
            res = r.get("result", {})
            if res.get("exceptionDetails"):
                return "JS-ERROR: " + str(
                    res["exceptionDetails"].get("exception", {}).get(
                        "description", ""))[:200]
            return res.get("result", {}).get("value")

        send("Page.enable")
        send("Runtime.enable")
        send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        if a.headful:
            send("Emulation.setDeviceMetricsOverride",
                 {"width": 1280, "height": 960, "deviceScaleFactor": 1,
                  "mobile": False})
            send("Page.setWebLifecycleState", {"state": "active"})
        send("Page.navigate", {"url": a.url})
        time.sleep(a.wait)

        def subst(s):
            """Replace __FILEQ:path__ with the JSON-quoted file contents."""
            import re as _re

            def rep(m):
                p = m.group(1)
                try:
                    val = open(p).read().strip()
                except Exception:
                    return '""'
                return json.dumps(val)
            return _re.sub(r"__FILEQ:(.+?)__", rep, s)

        def click_xy(x, y):
            x, y = float(x), float(y)
            send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x,
                                              "y": y, "button": "none",
                                              "buttons": 0})
            time.sleep(0.12)
            send("Input.dispatchMouseEvent",
                 {"type": "mousePressed", "x": x, "y": y, "button": "left",
                  "buttons": 1, "clickCount": 1})
            time.sleep(0.09)
            send("Input.dispatchMouseEvent",
                 {"type": "mouseReleased", "x": x, "y": y, "button": "left",
                  "buttons": 0, "clickCount": 1})

        for st in steps:
            if "wait" in st:
                time.sleep(float(st["wait"]))
                continue
            if "click_xy" in st:
                x, y = st["click_xy"]
                click_xy(x, y)
                print(f"[click_xy] -> ({x},{y})", flush=True)
                continue
            if "download_dir" in st:
                d = st["download_dir"]
                os.makedirs(d, exist_ok=True)
                send("Page.setDownloadBehavior", {"behavior": "allow",
                                                  "downloadPath": d})
                print(f"[download_dir] -> {d}", flush=True)
                continue
            if "nav" in st:
                send("Page.navigate", {"url": st["nav"]})
                print(f"[nav] -> {st['nav']}", flush=True)
                continue
            if "wait_file" in st:
                path = st["wait_file"]
                tmo = float(st.get("timeout", 180))
                t0 = time.time()
                while time.time() - t0 < tmo:
                    if os.path.exists(path) and open(path).read().strip():
                        break
                    time.sleep(1)
                print(f"[wait_file] -> {path} "
                      f"{'ready' if os.path.exists(path) else 'timeout'}",
                      flush=True)
                continue
            if "shot" in st and "js" not in st:
                r = send("Page.captureScreenshot", {"format": "png"})
                import base64
                open(os.path.join(a.out, st["shot"]), "wb").write(
                    base64.b64decode(r["result"]["data"]))
                print(f"[shot] -> {a.out}/{st['shot']}", flush=True)
                continue
            v = ev(subst(st["js"]))
            label = st.get("print") or st["js"][:60]
            print(f"[{label}] -> {str(v)[:400]}", flush=True)
            if st.get("save"):
                with open(os.path.join(a.out, st["save"]), "w") as f:
                    f.write(str(v))
            if st.get("shot"):
                r = send("Page.captureScreenshot", {"format": "png"})
                import base64
                open(os.path.join(a.out, st["shot"]), "wb").write(
                    base64.b64decode(r["result"]["data"]))
                print(f"  shot -> {a.out}/{st['shot']}", flush=True)

        r = send("Runtime.evaluate", {"expression":
                 "document.documentElement.outerHTML", "returnByValue": True})
        html = r["result"]["result"].get("value", "")
        open(os.path.join(a.out, "final.html"), "w").write(html)
        print(f"HTML {len(html)} -> {a.out}/final.html")
        print("URL:", ev("location.href"))
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
        reap(port)
        time.sleep(0.3)
        if not a.keep_profile and not a.profile:
            shutil.rmtree(profile, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
