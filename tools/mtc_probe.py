#!/usr/bin/env python3
"""Dump the MTCaptcha OOPIF DOM after clicking, list images/canvas, and try to
extract a challenge grid if one appears.

Usage: mtc_probe.py URL --profile DIR --out DIR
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


class C:
    def __init__(self, url):
        import websocket
        self.ws = websocket.create_connection(url, timeout=90, max_size=128 << 20)
        self.n = 0

    def send(self, m, p=None, sid=None):
        self.n += 1
        d = {"id": self.n, "method": m, "params": p or {}}
        if sid:
            d["sessionId"] = sid
        self.ws.send(json.dumps(d))
        while True:
            r = json.loads(self.ws.recv())
            if r.get("id") == self.n:
                return r

    def ev(self, expr, sid=None):
        r = self.send("Runtime.evaluate",
                      {"expression": expr, "returnByValue": True,
                       "awaitPromise": True}, sid=sid)
        res = r.get("result", {})
        if res.get("exceptionDetails"):
            return "ERR:" + str(res["exceptionDetails"]
                               .get("exception", {})
                               .get("description", ""))[:250]
        return res.get("result", {}).get("value")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out", default="/tmp/mp")
    ap.add_argument("--profile", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    port = 9800 + (os.getpid() % 120)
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
        page = next(t for t in tabs if t.get("type") == "page")
        wsu = (page["webSocketDebuggerUrl"].replace("localhost", "127.0.0.1")
               .replace("ws://127.0.0.1/", f"ws://127.0.0.1:{port}/"))
        c = C(wsu)
        c.send("Page.enable"); c.send("Runtime.enable")
        c.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        c.send("Page.navigate", {"url": a.url})
        time.sleep(10)
        c.ev("(()=>{const b=[...document.querySelectorAll('button')]"
             ".find(x=>/^AGREE$/i.test((x.innerText||'').trim()));"
             "if(b)b.click();return 1})()")
        time.sleep(2)
        c.ev("(()=>{const b=[...document.querySelectorAll('button,a')]"
             ".find(b=>/^download$/i.test((b.innerText||'').trim()));"
             "if(b)b.click();return 1})()")
        time.sleep(9)
        tg = c.send("Target.getTargets")["result"]["targetInfos"]
        mt = [t for t in tg if "mtcaptcha" in (t.get("url") or "")]
        sid = c.send("Target.attachToTarget",
                     {"targetId": mt[0]["targetId"],
                      "flatten": True})["result"]["sessionId"]
        c.send("Runtime.enable", {}, sid=sid)
        time.sleep(1)
        print("BEFORE full html:")
        print((c.ev("document.documentElement.outerHTML", sid=sid) or "")[:4000])
        print("\nimages:", json.dumps(c.ev("""(()=>{
          return [...document.querySelectorAll('img,canvas,svg')].map(e=>{
            const r=e.getBoundingClientRect();
            return {t:e.tagName,id:e.id,cls:(e.className||'').toString()
              .slice(0,30),src:(e.src||'').slice(0,80),
              x:Math.round(r.x),y:Math.round(r.y),
              w:Math.round(r.width),h:Math.round(r.height)};});})()""",
              sid=sid), indent=1)[:1500])
        # click the status button
        geo = c.ev("""(()=>{const e=document.querySelector(
          '#mtcap-statusbutton-1');if(!e)return null;const r=e.getBoundingClientRect();
          return {x:r.x,y:r.y,w:r.width,h:r.height};})()""", sid=sid)
        print("\nbutton:", geo)
        if geo:
            cx, cy = geo["x"] + geo["w"] / 2, geo["y"] + geo["h"] / 2
            for t, b in (("mouseMoved", 0), ("mousePressed", 1),
                         ("mouseReleased", 0)):
                c.send("Input.dispatchMouseEvent",
                       {"type": t, "x": cx, "y": cy, "button": "left",
                        "buttons": b, "clickCount": 1 if t != "mouseMoved" else 0},
                       sid=sid)
                time.sleep(0.15)
        for k in range(6):
            time.sleep(3)
            print(f"\n--- t+{3*(k+1)}s ---")
            print("text:", (c.ev("document.body.innerText", sid=sid) or "")
                  .replace("\n", " | ")[:300])
            print("imgs:", json.dumps(c.ev("""(()=>{
              return [...document.querySelectorAll('img,canvas')].map(e=>{
                const r=e.getBoundingClientRect();
                return {t:e.tagName,id:e.id,w:Math.round(r.width),
                  h:Math.round(r.height),src:(e.src||'').slice(0,60)};});})()""",
                  sid=sid))[:600])
            print("parent tok:", c.ev("(()=>{const e=document.querySelector("
                                      "'.mtcaptcha-verifiedtoken');"
                                      "return e?e.getAttribute('value').length:-1})()"))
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
