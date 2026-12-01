#!/usr/bin/env python3
"""Full MTCaptcha widget map: dump every visible element in the iframe with
page-absolute coordinates, then click the real checkbox and poll.

Usage: mtc_map.py URL --profile DIR --out DIR [--click x,y]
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
    ap.add_argument("--out", default="/tmp/mm")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--click", default=None)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    port = 9100 + (os.getpid() % 90)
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
        time.sleep(10)
        tgt = [t for t in c.send("Target.getTargets")["result"]["targetInfos"]
               if "mtcaptcha" in (t.get("url") or "")][0]
        sid = c.send("Target.attachToTarget",
                     {"targetId": tgt["targetId"],
                      "flatten": True})["result"]["sessionId"]
        c.send("Runtime.enable", {}, sid=sid)
        time.sleep(1)
        print("=== ALL VISIBLE ELEMENTS IN IFRAME ===")
        print(json.dumps(c.ev("""(()=>{
          const o=[];
          document.querySelectorAll('*').forEach(e=>{
            const r=e.getBoundingClientRect();
            if(r.width>2&&r.height>2) o.push({
              t:e.tagName, id:e.id, cls:(e.className||'').toString().slice(0,45),
              x:Math.round(r.x), y:Math.round(r.y),
              w:Math.round(r.width), h:Math.round(r.height),
              cur:getComputedStyle(e).cursor,
              txt:(e.innerText||'').replace(/\\s+/g,' ').slice(0,40)});});
          return o;})()""", sid=sid), indent=0)[:6000])
        print("\n=== BUTTON OUTERHTML ===")
        print((c.ev("""(()=>{const b=document.querySelector(
          '#mtcap-statusbutton-1');return b?b.outerHTML:'none'})()""",
          sid=sid) or "")[:1200])
        print("\n=== IMG SIZES ===")
        print(json.dumps(c.ev("""(()=>{
          return [...document.querySelectorAll('img')].map(e=>{
            const r=e.getBoundingClientRect();
            return {id:e.id, nw:e.naturalWidth, nh:e.naturalHeight,
              w:Math.round(r.width),h:Math.round(r.height),
              src:(e.src||'').slice(0,40)};});})()""", sid=sid)))

        if a.click:
            x, y = [float(v) for v in a.click.split(",")]
            for t, b in (("mouseMoved", 0), ("mousePressed", 1),
                         ("mouseReleased", 0)):
                c.send("Input.dispatchMouseEvent",
                       {"type": t, "x": x, "y": y, "button": "left",
                        "buttons": b,
                        "clickCount": 1 if t != "mouseMoved" else 0})
                time.sleep(0.2)
            print(f"\nclicked page ({x},{y})")
            for k in range(8):
                time.sleep(3)
                pt = c.ev("(()=>{const e=document.querySelector("
                          "'.mtcaptcha-verifiedtoken');"
                          "return e?e.getAttribute('value').length:-1})()")
                ft = c.ev("(document.body.innerText||'')"
                          ".replace(/\\s+/g,' ').slice(0,150)", sid=sid)
                print(f"  t+{3*(k+1)}s token={pt} | {ft}")
                if isinstance(pt, int) and pt > 20:
                    print("TOKEN CAPTURED")
                    break
            r = c.send("Page.captureScreenshot", {"format": "png"})
            open(os.path.join(a.out, "clicked.png"), "wb").write(
                base64.b64decode(r["result"]["data"]))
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
