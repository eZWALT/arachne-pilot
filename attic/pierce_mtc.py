#!/usr/bin/env python3
"""Pierce the DOM (iframes + shadow roots) to find and click MTCaptcha's
checkbox, then report the verified token.

Usage: pierce_mtc.py URL --profile DIR --out DIR
"""
import argparse, base64, json, os, signal, subprocess, sys, time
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
    ap.add_argument("--out", default="/tmp/prc")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--wait", type=float, default=10)
    ap.add_argument("--rounds", type=int, default=3)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    port = 9450 + (os.getpid() % 200)
    flags = [CHROME, f"--remote-debugging-port={port}",
             f"--user-data-dir={a.profile}", "--no-first-run",
             "--no-default-browser-check", "--disable-extensions",
             "--disable-backgrounding-occluded-windows",
             "--disable-renderer-backgrounding",
             "--disable-background-timer-throttling",
             "--use-angle=metal", "--mute-audio",
             "--window-size=1280,960", "--start-maximized", "about:blank"]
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
        page = next(t for t in tabs if t.get("type") == "page")
        wsu = (page["webSocketDebuggerUrl"].replace("localhost", "127.0.0.1")
               .replace("ws://127.0.0.1/", f"ws://127.0.0.1:{port}/"))
        ws = websocket.create_connection(wsu, timeout=60, max_size=96 << 20)
        n = [0]

        def send(m, p=None):
            n[0] += 1
            ws.send(json.dumps({"id": n[0], "method": m, "params": p or {}}))
            while True:
                r = json.loads(ws.recv())
                if r.get("id") == n[0]:
                    return r

        def ev(expr):
            r = send("Runtime.evaluate", {"expression": expr,
                                          "returnByValue": True,
                                          "awaitPromise": True})
            res = r.get("result", {})
            if res.get("exceptionDetails"):
                return "ERR:" + str(res["exceptionDetails"]
                                   .get("exception", {})
                                   .get("description", ""))[:200]
            return res.get("result", {}).get("value")

        send("Page.enable")
        send("Runtime.enable")
        send("DOM.enable")
        send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        send("Page.navigate", {"url": a.url})
        time.sleep(a.wait)
        ev("(()=>{const b=[...document.querySelectorAll('button')]"
           ".find(x=>/^AGREE$/i.test((x.innerText||'').trim()));"
           "if(b)b.click();return 1})()")
        time.sleep(2)
        print("dl:", ev("(()=>{const b=[...document.querySelectorAll("
                        "'button,a')].find(b=>/^download$/i"
                        ".test((b.innerText||'').trim()));"
                        "if(b){b.click();return 'clicked'}return 'none'})()"))
        time.sleep(9)

        doc = send("DOM.getDocument", {"depth": -1, "pierce": True})["result"]["root"]

        def walk(node, path=""):
            yield node, path
            for c in node.get("children", []) + node.get("shadowRoots", []):
                yield from walk(c, path)
            if "contentDocument" in node:
                yield from walk(node["contentDocument"], path)

        flat = list(walk(doc))
        print(f"pierced nodes: {len(flat)}")
        mt = [(nd, p) for nd, p in flat
              if "mtcaptcha" in json.dumps(nd.get("attributes", []))]
        print(f"mtcaptcha nodes: {len(mt)}")
        for nd, p in mt[:4]:
            print(f"  {nd['nodeName']} attrs={nd.get('attributes')}")
        # any node inside a frame whose doc URL is mtcaptcha
        for nd, p in flat:
            nm = nd.get("nodeName", "")
            if nm in ("INPUT", "BUTTON", "DIV", "LABEL", "A"):
                attrs = dict(zip(nd.get("attributes", [])[::2],
                                 nd.get("attributes", [])[1::2]))
                txt = (nd.get("nodeValue") or "") + attrs.get("id", "") + \
                      attrs.get("class", "") + attrs.get("type", "")
                if "checkbox" in txt.lower() or "cb" in (attrs.get("class", "") or "").lower():
                    print(f"  cand {nm} {attrs}")

        # find iframe node ids for mtcaptcha and use its contentDocument
        frames = [nd for nd, _ in flat if nd.get("nodeName") == "IFRAME"]
        print(f"iframes: {len(frames)}")
        for f in frames:
            attrs = dict(zip(f.get("attributes", [])[::2],
                             f.get("attributes", [])[1::2]))
            print("  iframe", attrs.get("src", "")[:70],
                  "hasDoc", "contentDocument" in f)
            if "mtcaptcha" in attrs.get("src", "") and "contentDocument" in f:
                sub = f["contentDocument"]
                subflat = list(walk(sub))
                print(f"   -> {len(subflat)} nodes inside")
                for nd in subflat:
                    nm = nd.get("nodeName")
                    if nm in ("INPUT", "BUTTON", "DIV", "LABEL", "A", "SPAN"):
                        sa = dict(zip(nd.get("attributes", [])[::2],
                                      nd.get("attributes", [])[1::2]))
                        if sa:
                            print(f"      {nm} {json.dumps(sa)[:150]}")
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
        reap(port)
        time.sleep(0.3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
