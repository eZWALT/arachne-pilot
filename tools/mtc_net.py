#!/usr/bin/env python3
"""Attach to the MTCaptcha OOPIF, enable Network+Log, click the status button,
and print every request/response/error the widget itself makes.

Usage: mtc_net.py URL --profile DIR --out DIR
"""
import argparse, base64, json, os, signal, subprocess, sys, threading, time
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
    """Reader thread keeps events; send() is id-matched under a lock."""

    def __init__(self, url):
        import websocket
        self.ws = websocket.create_connection(url, timeout=120,
                                              max_size=256 << 20)
        self.n = 0
        self.ev = []
        self.pend = {}
        self.lk = threading.Lock()
        threading.Thread(target=self._rd, daemon=True).start()

    def _rd(self):
        while True:
            try:
                raw = self.ws.recv()
            except Exception:
                return
            m = json.loads(raw)
            if "id" in m:
                with self.lk:
                    self.pend[m["id"]] = m
            else:
                self.ev.append(m)

    def send(self, method, params=None, sid=None, timeout=60):
        self.n += 1
        mid = self.n
        d = {"id": mid, "method": method, "params": params or {}}
        if sid:
            d["sessionId"] = sid
        self.ws.send(json.dumps(d))
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self.lk:
                if mid in self.pend:
                    return self.pend.pop(mid)
            time.sleep(0.01)
        return {"error": "timeout"}

    def js(self, expr, sid=None):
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
    ap.add_argument("--out", default="/tmp/mn")
    ap.add_argument("--profile", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    port = 9150 + (os.getpid() % 80)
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
        c.js("(()=>{const b=[...document.querySelectorAll('button')]"
             ".find(x=>/^AGREE$/i.test((x.innerText||'').trim()));"
             "if(b)b.click();return 1})()")
        time.sleep(2)
        c.js("(()=>{const b=[...document.querySelectorAll('button,a')]"
             ".find(b=>/^download$/i.test((b.innerText||'').trim()));"
             "if(b)b.click();return 1})()")
        time.sleep(10)
        tgt = [t for t in c.send("Target.getTargets")["result"]["targetInfos"]
               if "mtcaptcha" in (t.get("url") or "")][0]
        sid = c.send("Target.attachToTarget",
                     {"targetId": tgt["targetId"],
                      "flatten": True})["result"]["sessionId"]
        for m in ("Runtime.enable", "Network.enable", "Log.enable"):
            c.send(m, {}, sid=sid)
        time.sleep(1.5)
        mark = len(c.ev)
        print("clicking status button...")
        geo = c.js("""(()=>{const e=document.querySelector(
          '#mtcap-statusbutton-1');const r=e.getBoundingClientRect();
          return {x:r.x+r.width/2,y:r.y+r.height/2};})()""", sid=sid)
        for t, b in (("mouseMoved", 0), ("mousePressed", 1),
                     ("mouseReleased", 0)):
            c.send("Input.dispatchMouseEvent",
                   {"type": t, "x": geo["x"], "y": geo["y"],
                    "button": "left", "buttons": b,
                    "clickCount": 1 if t != "mouseMoved" else 0}, sid=sid)
            time.sleep(0.2)
        time.sleep(12)

        print("\n=== widget network after click ===")
        reqs = {}
        for e in c.ev[mark:]:
            m = e.get("method")
            p = e.get("params", {})
            if m == "Network.requestWillBeSent":
                r = p["request"]
                reqs[p["requestId"]] = r["url"]
                print(f"  REQ  {r['method']:4s} {r['url'][:150]}")
                if r.get("postData"):
                    print(f"       post: {r['postData'][:300]}")
            elif m == "Network.responseReceived":
                print(f"  RES  {p['response']['status']} "
                      f"{p['response']['url'][:130]}")
            elif m == "Network.loadingFailed":
                print(f"  FAIL {p.get('errorText','')} "
                      f"{reqs.get(p['requestId'],'?')[:110]}")
            elif m == "Log.entryAdded":
                en = p["entry"]
                print(f"  LOG  {en.get('level')} "
                      f"{(en.get('text') or '')[:200]}")
            elif m == "Runtime.exceptionThrown":
                d = p.get("exceptionDetails", {})
                print(f"  EXC  {str(d.get('text',''))[:150]} "
                      f"{str(d.get('exception',{}).get('description',''))[:150]}")
        print("\nstatus:", c.js("""(()=>{try{const s=
          window.mtcaptcha.getStatus();return JSON.stringify({
          c:s.statusCode,d:s.statusDesc,v:s.isVerified,
          t:(s.verifiedToken||'').length});}catch(e){
          return 'e:'+e.message}})()""", sid=sid))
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
