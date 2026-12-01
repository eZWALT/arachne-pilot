#!/usr/bin/env python3
"""Generic CDP page loader + network sniffer.

Usage:
  python3 cdp_sniff.py URL [--wait 12] [--out DIR] [--grep REGEX] [--click CSS]
                             [--headful] [--dump-html]

Prints every network response URL (and saves bodies matching --grep).
Always reaps its own Chrome process group + temp profile when done.
"""
import argparse, base64, json, os, re, shutil, signal, subprocess, sys, tempfile, time
import urllib.request

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def http(url, timeout=2):
    req = urllib.request.Request(url, headers={"Host": "127.0.0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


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
    ap.add_argument("--wait", type=float, default=10)
    ap.add_argument("--out", default="/tmp/sniff")
    ap.add_argument("--grep", default=None)
    ap.add_argument("--click", default=None)
    ap.add_argument("--headful", action="store_true")
    ap.add_argument("--dump-html", action="store_true")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=1000)
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="cdpsniff-")
    port = 9500 + (os.getpid() % 300)
    flags = [CHROME, f"--remote-debugging-port={port}",
             f"--user-data-dir={profile}", "--no-first-run",
             "--no-default-browser-check", "--disable-extensions",
             "--disable-backgrounding-occluded-windows",
             "--disable-renderer-backgrounding",
             "--disable-background-timer-throttling",
             "--use-angle=metal", "--mute-audio",
             f"--window-size={a.width},{a.height}"]
    flags.append("--headless=new" if not a.headful else "--start-maximized")
    flags.append("about:blank")
    proc = subprocess.Popen(flags, stdout=subprocess.DEVNULL,
                            stderr=open("/tmp/sniff-chrome.log","w"), start_new_session=True)
    try:
        for _ in range(120):
            try:
                tabs = http(f"http://127.0.0.1:{port}/json/list")
                if tabs:
                    break
            except Exception:
                pass
            time.sleep(0.25)
        else:
            print("chrome never came up", file=sys.stderr)
            return 2

        import websocket
        page = next((t for t in tabs if t.get("type") == "page"), tabs[0])
        wsurl = (page["webSocketDebuggerUrl"]
                 .replace("localhost", "127.0.0.1")
                 .replace("ws://127.0.0.1/", f"ws://127.0.0.1:{port}/"))
        ws = None
        for attempt in range(10):
            try:
                ws = websocket.create_connection(wsurl, timeout=15,
                                                max_size=200 << 20)
                break
            except Exception as e:
                if attempt == 9:
                    print(f"ws connect failed: {e} ({wsurl}) port={port} "
                          f"alive={proc.poll() is None}", file=sys.stderr)
                    print(open("/tmp/sniff-chrome.log").read()[-1500:],
                          file=sys.stderr)
                    raise
                time.sleep(0.5)
        n = [0]

        def send(method, params=None):
            n[0] += 1
            ws.send(json.dumps({"id": n[0], "method": method,
                                "params": params or {}}))
            while True:
                m = json.loads(ws.recv())
                if m.get("id") == n[0]:
                    return m

        send("Page.enable")
        send("Network.enable")
        send("Emulation.setDeviceMetricsOverride",
             {"width": a.width, "height": a.height, "deviceScaleFactor": 1,
              "mobile": False})
        if not a.headful:
            send("Emulation.setFocusEmulationEnabled", {"enabled": True})
            send("Page.setWebLifecycleState", {"state": "active"})
        send("Page.navigate", {"url": a.url})

        seen, hits = set(), []
        pat = re.compile(a.grep) if a.grep else None
        t0 = time.time()
        clicked = False
        ws.settimeout(0.4)
        while time.time() - t0 < a.wait:
            if a.click and not clicked and time.time() - t0 > a.wait * 0.4:
                clicked = True
                send("Runtime.evaluate", {
                    "expression": f"""(()=>{{const e=document.querySelector({json.dumps(a.click)});
                        if(e){{e.click();return 'clicked'}}return 'no-el'}})()""",
                    "returnByValue": True})
            try:
                m = json.loads(ws.recv())
            except Exception:
                continue
            if m.get("method") == "Network.responseReceived":
                r = m["params"]["response"]
                u = r["url"]
                if u in seen:
                    continue
                seen.add(u)
                hits.append((r["status"], r.get("mimeType", ""), u))
                if pat and pat.search(u) and r["status"] == 200:
                    try:
                        b = send("Network.getResponseBody",
                                 {"requestId": m["params"]["requestId"]})
                        body = b["result"].get("body", "")
                        if b["result"].get("base64Encoded"):
                            raw = base64.b64decode(body)
                        else:
                            raw = body.encode()
                        name = re.sub(r"[^A-Za-z0-9._-]", "_", u.split("?")[0])[-90:]
                        with open(os.path.join(a.out, name), "wb") as f:
                            f.write(raw)
                        print(f"SAVED {len(raw):>9} {name}  <- {u[:110]}")
                    except Exception as e:
                        print(f"  (body fail {e})")
            elif m.get("method") == "Network.loadingFailed":
                pass

        if a.dump_html:
            r = send("Runtime.evaluate", {"expression":
                     "document.documentElement.outerHTML", "returnByValue": True})
            html = r["result"]["result"].get("value", "")
            with open(os.path.join(a.out, "page.html"), "w") as f:
                f.write(html)
            print(f"HTML {len(html)} bytes -> {a.out}/page.html")

        with open(os.path.join(a.out, "requests.txt"), "w") as f:
            for s, mt, u in hits:
                f.write(f"{s}\t{mt}\t{u}\n")
        print(f"\n--- {len(hits)} responses")
        for s, mt, u in hits:
            if s >= 400:
                print(f"  {s} {u[:150]}")
        json.dump(hits, open(os.path.join(a.out, "requests.json"), "w"), indent=1)
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
        reap(port)
        time.sleep(0.2)
        shutil.rmtree(profile, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
