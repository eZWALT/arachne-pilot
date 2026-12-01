#!/usr/bin/env python3
"""CDP client with a real event loop, so iframe execution contexts are never
dropped. Drives CGTrader's MTCaptcha modal and reports/click the real widget.

Usage: mtc_drive.py URL --profile DIR --out DIR [--click-coord X,Y]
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


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.n = 0
        self.pending = {}
        self.events = []
        self.lock = threading.Lock()
        self.ready = threading.Event()
        self.t = threading.Thread(target=self._reader, daemon=True)
        self.t.start()
        self.ready.wait(10)

    def _reader(self):
        self.ready.set()
        while True:
            try:
                raw = self.ws.recv()
            except Exception:
                return
            try:
                m = json.loads(raw)
            except Exception:
                continue
            if "id" in m:
                with self.lock:
                    self.pending[m["id"]] = m
            else:
                if m.get("method") in (
                        "Runtime.executionContextCreated",
                        "Runtime.executionContextDestroyed",
                        "Runtime.executionContextsCleared",
                        "Target.attachedToTarget",
                        "Runtime.consoleAPICalled",
                        "Log.entryAdded",
                        "Network.responseReceived",
                        "Network.loadingFailed",
                        "Runtime.exceptionThrown"):
                    self.events.append(m)

    def send(self, method, params=None, timeout=30):
        self.n += 1
        mid = self.n
        msg = {"id": mid, "method": method, "params": params or {}}
        if self.ctx is not None:
            msg["sessionId"] = self.ctx
        self.ws.send(json.dumps(msg))
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self.lock:
                if mid in self.pending:
                    return self.pending.pop(mid)
            time.sleep(0.01)
        return {"error": "timeout"}

    ctx = None

    def ev(self, expr, context_id=None):
        p = {"expression": expr, "returnByValue": True, "awaitPromise": True}
        if context_id:
            p["contextId"] = context_id
        r = self.send("Runtime.evaluate", p)
        res = r.get("result", {})
        if res.get("exceptionDetails"):
            return "ERR:" + str(res["exceptionDetails"]
                               .get("exception", {})
                               .get("description", ""))[:250]
        return res.get("result", {}).get("value")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out", default="/tmp/md")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--wait", type=float, default=10)
    ap.add_argument("--click-coord", default=None)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    port = 9500 + (os.getpid() % 200)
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
        ws = websocket.create_connection(wsu, timeout=90, max_size=128 << 20)
        c = CDP(ws)
        c.send("Page.enable")
        c.send("Runtime.enable")
        c.send("Log.enable")
        c.send("Network.enable")
        c.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        c.send("Page.navigate", {"url": a.url})
        time.sleep(a.wait)
        c.ev("(()=>{const b=[...document.querySelectorAll('button')]"
             ".find(x=>/^AGREE$/i.test((x.innerText||'').trim()));"
             "if(b)b.click();return 1})()")
        time.sleep(2)
        print("dl:", c.ev("(()=>{const b=[...document.querySelectorAll("
                          "'button,a')].find(b=>/^download$/i"
                          ".test((b.innerText||'').trim()));"
                          "if(b){b.click();return 'clicked'}return 'none'})()"))
        time.sleep(9)

        ctxs = {}
        for e in c.events:
            if e["method"] == "Runtime.executionContextCreated":
                cc = e["params"]["context"]
                ctxs[cc["id"]] = (cc.get("auxData", {}).get("frameId", "?"),
                                   cc.get("origin", ""), cc.get("name", ""))
        print(f"\nexecution contexts: {len(ctxs)}")
        for cid, (fid, origin, name) in ctxs.items():
            print(f"  ctx {cid} frame={fid[:8]} origin={origin[:50]}")

        ft = c.send("Page.getFrameTree")["result"]["frameTree"]

        def walk(node, depth=0):
            yield node["frame"], depth
            for ch in node.get("childFrames", []):
                yield from walk(ch, depth + 1)

        frames = list(walk(ft))
        print(f"\nframes: {len(frames)}")
        target = [(f, d) for f, d in frames
                  if "mtcaptcha" in (f.get("url") or "")]
        print(f"mtcaptcha frames: {len(target)}")
        for f, d in target:
            print(f"  {f['id'][:10]} d{d} {f.get('url','')[:80]}")

        if target and target[0][0]["url"].startswith("https://service.mtcaptcha"):
            fid = target[0][0]["id"]
            cid = next((k for k, v in ctxs.items() if v[0] == fid), None)
            print(f"\n--- mtcaptcha ctx={cid}")
            if cid:
                print("len:", c.ev("document.documentElement.outerHTML.length",
                                   context_id=cid))
                print("body:", (c.ev("document.body.innerHTML", context_id=cid)
                                or "")[:1500])
                print("\nels:", json.dumps(c.ev("""(()=>{
                  const o=[];document.querySelectorAll('*').forEach(e=>{
                    const r=e.getBoundingClientRect();
                    if(r.width>0&&r.height>0)o.push({t:e.tagName,id:e.id,
                      cls:(e.className||'').toString().slice(0,30),
                      x:Math.round(r.x),y:Math.round(r.y),
                      w:Math.round(r.width),h:Math.round(r.height),
                      txt:(e.innerText||'').trim().slice(0,25)});});
                  return o.slice(0,25);})()""", context_id=cid), indent=1)[:2500])
                print("\napi:", c.ev(
                    "typeof window.mtcaptcha+'|'+JSON.stringify("
                    "Object.keys(window.mtcaptcha||{}))", context_id=cid))
                # Try clicking inside the frame
                print("\nclick-in-frame:", c.ev("""(()=>{
                  const cs=[...document.querySelectorAll('*')].filter(e=>{
                    const r=e.getBoundingClientRect();
                    return r.width>8&&r.height>8;});
                  const ordered=cs.filter(e=>/checkbox|check|cb-|chk/i
                    .test((e.id||'')+' '+(e.className||'')));
                  if(ordered.length){ordered[0].click();
                    return 'clicked '+ordered[0].tagName+'#'+ordered[0].id+
                      '.'+ordered[0].className}
                  return 'none: '+cs.slice(0,12).map(e=>e.tagName+'#'+
                    (e.id||'')+'.'+(e.className||'').toString().slice(0,12))
                    .join(' | ');})()""", context_id=cid))
                for k in range(3):
                    time.sleep(3)
                    print(f"  t+{3*(k+1)}s:", c.ev("""(()=>{
                      try{const s=window.mtcaptcha.getStatus();
                        return JSON.stringify({c:s.statusCode,d:s.statusDesc,
                          v:s.isVerified,t:(s.verifiedToken||'').length});}
                      catch(e){return 'e:'+e.message}})()""", context_id=cid))

        if a.click_coord:
            x, y = [float(v) for v in a.click_coord.split(",")]
            for t in ("mouseMoved", "mousePressed", "mouseReleased"):
                p = {"type": t, "x": x, "y": y}
                if t != "mouseMoved":
                    p.update({"button": "left",
                              "buttons": 1 if t == "mousePressed" else 0,
                              "clickCount": 1})
                c.send("Input.dispatchMouseEvent", p)
                time.sleep(0.1)
            time.sleep(4)
            print("\nafter coord click token len:",
                  c.ev("(()=>{const e=document.querySelector("
                       "'.mtcaptcha-verifiedtoken');"
                       "return e?e.getAttribute('value').length:-1})()"))

        r = c.send("Page.captureScreenshot", {"format": "png"})
        open(os.path.join(a.out, "shot.png"), "wb").write(
            base64.b64decode(r["result"]["data"]))
        print("\nconsole/log events:",
              [(e["method"], str(e["params"])[:160]) for e in c.events
               if e["method"] in ("Log.entryAdded", "Runtime.exceptionThrown")]
              [:6])
        print("\n--- mtcaptcha network ---")
        for e in c.events:
            if e["method"] == "Network.responseReceived":
                r = e["params"]["response"]
                if "mtcaptcha" in r["url"] or "mtcap" in r["url"]:
                    print(f"  {r['status']} {r.get('mimeType','')} {r['url'][:140]}")
            elif e["method"] == "Network.loadingFailed":
                p = e["params"]
                print(f"  FAIL {p.get('errorText','')} type={p.get('type','')} "
                      f"req={p.get('requestId','')[:12]}")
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
