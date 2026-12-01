#!/usr/bin/env python3
"""Find the MTCaptcha iframe as a separate CDP target, attach, inspect, click.

Usage: mtc_target.py URL --profile DIR --out DIR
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
    ap.add_argument("--out", default="/tmp/mt")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--wait", type=float, default=10)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    port = 9600 + (os.getpid() % 150)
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

        class C:
            def __init__(self, url):
                self.ws = websocket.create_connection(url, timeout=90,
                                                      max_size=128 << 20)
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
                                       .get("description", ""))[:200]
                return res.get("result", {}).get("value")

        c = C(wsu)
        c.send("Page.enable")
        c.send("Runtime.enable")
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
        time.sleep(10)

        tg = c.send("Target.getTargets")["result"]["targetInfos"]
        print(f"\ntargets: {len(tg)}")
        for t in tg:
            print(f"  {t['type']:12s} {t.get('url','')[:90]}")

        mt = [t for t in tg if "mtcaptcha" in (t.get("url") or "")]
        if not mt:
            print("no mtcaptcha target")
            return 1
        at = c.send("Target.attachToTarget",
                    {"targetId": mt[0]["targetId"], "flatten": True})
        sid = at["result"]["sessionId"]
        print(f"\nattached sid={sid[:10]}")
        c.send("Runtime.enable", {}, sid=sid)
        time.sleep(1)
        print("doclen:", c.ev("document.documentElement.outerHTML.length", sid=sid))
        print("body:", (c.ev("document.body.innerHTML", sid=sid) or "")[:2000])
        print("\nels:", json.dumps(c.ev("""(()=>{
          const o=[];document.querySelectorAll('*').forEach(e=>{
            const r=e.getBoundingClientRect();
            if(r.width>0&&r.height>0)o.push({t:e.tagName,id:e.id,
              cls:(e.className||'').toString().slice(0,30),
              x:Math.round(r.x),y:Math.round(r.y),
              w:Math.round(r.width),h:Math.round(r.height),
              txt:(e.innerText||'').trim().slice(0,30)});});
          return o.slice(0,30);})()""", sid=sid), indent=1)[:3000])
        print("\napi:", c.ev("typeof window.mtcaptcha+'|'+JSON.stringify("
                             "Object.keys(window.mtcaptcha||{}))", sid=sid))
        print("\nclick:", c.ev("""(()=>{
          const cs=[...document.querySelectorAll('*')].filter(e=>{
            const r=e.getBoundingClientRect();return r.width>8&&r.height>8;});
          const c1=cs.filter(e=>/checkbox|check|cb/i.test(
            (e.id||'')+' '+(e.className||'')));
          if(c1.length){c1[0].click();return 'clicked '+c1[0].tagName+'#'+
            c1[0].id+'.'+c1[0].className}
          return 'none';})()""", sid=sid))
        for k in range(4):
            time.sleep(3)
            print(f"  t+{3*(k+1)}:", c.ev("""(()=>{try{const s=
              window.mtcaptcha.getStatus();return JSON.stringify(
              {c:s.statusCode,d:s.statusDesc,v:s.isVerified,
               t:(s.verifiedToken||'').length});}catch(e){
               return 'e:'+e.message}})()""", sid=sid))
        r = c.send("Page.captureScreenshot", {"format": "png"})
        open(os.path.join(a.out, "shot.png"), "wb").write(
            base64.b64decode(r["result"]["data"]))
        print("\nparent token:", c.ev(
            "(()=>{const e=document.querySelector('.mtcaptcha-verifiedtoken');"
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
