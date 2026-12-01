#!/usr/bin/env python3
"""Attach to cross-origin (OOPIF) MTCaptcha frames via flattened targets and
inspect / click the real widget.

Usage: oopif_mtc.py URL --profile DIR --out DIR [--act]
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


class S:
    def __init__(self, ws, sid=None):
        self.ws, self.sid, self.n = ws, sid, [0]

    def send(self, m, p=None):
        self.n[0] += 1
        msg = {"id": self.n[0], "method": m, "params": p or {}}
        if self.sid:
            msg["sessionId"] = self.sid
        self.ws.send(json.dumps(msg))
        while True:
            r = json.loads(self.ws.recv())
            if r.get("id") == self.n[0]:
                return r

    def ev(self, expr):
        r = self.send("Runtime.evaluate", {"expression": expr,
                                           "returnByValue": True,
                                           "awaitPromise": True})
        res = r.get("result", {})
        if res.get("exceptionDetails"):
            return "ERR:" + str(res["exceptionDetails"]
                               .get("exception", {})
                               .get("description", ""))[:200]
        return res.get("result", {}).get("value")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out", default="/tmp/oop")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--wait", type=float, default=10)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    port = 9400 + (os.getpid() % 250)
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
        ws = websocket.create_connection(wsu, timeout=60, max_size=64 << 20)
        main_s = S(ws)
        kids = []          # (sessionId, url)
        pending = []

        # auto-attach so OOPIFs report themselves
        def drain():
            ws.settimeout(0.5)
            try:
                while True:
                    r = json.loads(ws.recv())
                    if r.get("method") == "Target.attachedToTarget":
                        p = r["params"]
                        kids.append((p["sessionId"],
                                     p.get("targetInfo", {}).get("url", "")))
                    elif r.get("method") == "Target.attachedToTarget":
                        pass
                    pending.append(r)
            except Exception:
                pass

        ws.settimeout(3)
        main_s.send("Target.setAutoAttach",
                    {"autoAttach": True, "waitForDebuggerOnStart": False,
                     "flatten": True})
        main_s.send("Page.enable")
        main_s.send("Runtime.enable")
        main_s.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        main_s.send("Page.navigate", {"url": a.url})
        time.sleep(a.wait)
        drain()
        main_s.ev("(()=>{const b=[...document.querySelectorAll('button')]"
                  ".find(x=>/^AGREE$/i.test((x.innerText||'').trim()));"
                  "if(b)b.click();return 1})()")
        time.sleep(2)
        print("dl:", main_s.ev(
            "(()=>{const b=[...document.querySelectorAll('button,a')]"
            ".find(b=>/^download$/i.test((b.innerText||'').trim()));"
            "if(b){b.click();return 'clicked'}return 'none'})()"))
        time.sleep(9)
        drain()
        print(f"\nattached targets: {len(kids)}")
        for sid, url in kids:
            print(f"  {sid[:10]} {url[:100]}")

        mt = [(s, u) for s, u in kids if "mtcaptcha" in u]
        if not mt:
            print("NO mtcaptcha OOPIF")
            return 1
        sid, url = mt[0]
        ms = S(ws, sid)
        print("\n--- inside mtcaptcha iframe ---")
        print("html len:", ms.ev("document.documentElement.outerHTML.length"))
        print("body:", (ms.ev("document.body.innerHTML") or "")[:1200])
        print("\nelements:", json.dumps(ms.ev("""(()=>{
          const o=[];
          document.querySelectorAll('*').forEach(e=>{
            const r=e.getBoundingClientRect();
            if(r.width>0&&r.height>0) o.push({t:e.tagName,id:e.id,
              cls:(e.className||'').toString().slice(0,40),
              x:Math.round(r.x),y:Math.round(r.y),
              w:Math.round(r.width),h:Math.round(r.height),
              txt:(e.innerText||'').trim().slice(0,30)});});
          return o.slice(0,20);})()"""), indent=1)[:2000])
        print("\nmtcaptcha api in frame:", ms.ev(
            "typeof window.mtcaptcha + '|' + "
            "JSON.stringify(Object.keys(window.mtcaptcha||{}))"))
        # click the checkbox inside the iframe (same-origin there)
        print("\nclick:", ms.ev("""(()=>{
          const cands=[...document.querySelectorAll('*')].filter(e=>{
            const r=e.getBoundingClientRect();
            return r.width>8&&r.height>8;});
          for(const e of cands){
            if(/checkbox|cb|check/i.test((e.id||'')+' '+(e.className||''))){
              e.click(); return 'clicked '+e.tagName+'#'+e.id+'.'+e.className;
            }}
          const btn=[...document.querySelectorAll('button,a,div')]
            .find(e=>/verify|check/i.test((e.innerText||'')));
          if(btn){btn.click(); return 'clicked-btn '+btn.innerText.slice(0,20)}
          return 'no-candidate: '+cands.slice(0,10)
            .map(e=>e.tagName+'#'+e.id).join(',');
        })()"""))
        for k in range(4):
            time.sleep(3)
            print(f"  t+{3*(k+1)}s:", ms.ev("""(()=>{
              try{const s=window.mtcaptcha?window.mtcaptcha.getStatus():null;
                return s?JSON.stringify({c:s.statusCode,d:s.statusDesc,
                  v:s.isVerified,t:(s.verifiedToken||'').length}):'no-mt';}
              catch(e){return 'e:'+e.message}})()"""))
        r = main_s.send("Page.captureScreenshot", {"format": "png"})
        open(os.path.join(a.out, "final.png"), "wb").write(
            base64.b64decode(r["result"]["data"]))
        tok = main_s.ev("(()=>{const e=document.querySelector("
                        "'.mtcaptcha-verifiedtoken');"
                        "return e?e.getAttribute('value').length:-1})()")
        print("\nparent token attr length:", tok)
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
