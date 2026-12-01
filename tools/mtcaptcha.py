#!/usr/bin/env python3
"""Drive the MTCaptcha widget on CGTrader: locate the child frame, dump its
DOM, click its checkbox, and report the verified token.

Usage: mtcaptcha.py URL --profile DIR [--attempts N]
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
    ap.add_argument("--out", default="/tmp/mtc")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--wait", type=float, default=9)
    ap.add_argument("--attempts", type=int, default=3)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    port = 9300 + (os.getpid() % 300)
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
        n = [0]
        evs = []

        def send(m, p=None):
            n[0] += 1
            ws.send(json.dumps({"id": n[0], "method": m, "params": p or {}}))
            while True:
                r = json.loads(ws.recv())
                if "method" in r:
                    evs.append(r)
                if r.get("id") == n[0]:
                    return r

        def ev(expr, ctx=None):
            p = {"expression": expr, "returnByValue": True,
                 "awaitPromise": True}
            if ctx:
                p["contextId"] = ctx
            r = send("Runtime.evaluate", p)
            res = r.get("result", {})
            if res.get("exceptionDetails"):
                return "ERR:" + str(res["exceptionDetails"].get(
                    "exception", {}).get("description", ""))[:200]
            return res.get("result", {}).get("value")

        def shot(name):
            r = send("Page.captureScreenshot", {"format": "png"})
            open(os.path.join(a.out, name), "wb").write(
                base64.b64decode(r["result"]["data"]))

        def ctx_for_frame(fid):
            best = None
            for e in evs:
                if e.get("method") == "Runtime.executionContextCreated":
                    c = e["params"]["context"]
                    if c.get("auxData", {}).get("frameId") == fid:
                        best = c["id"]
            return best

        send("Page.enable")
        send("Runtime.enable")
        send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        send("Page.navigate", {"url": a.url})
        time.sleep(a.wait)
        ev("(()=>{const b=[...document.querySelectorAll('button')]"
           ".find(x=>/^AGREE$/i.test((x.innerText||'').trim()));if(b)b.click()"
           ";return 1})()")
        time.sleep(2)
        print("dl:", ev("(()=>{const b=[...document.querySelectorAll('button,a')]"
                        ".find(b=>/^download$/i.test((b.innerText||'').trim()));"
                        "if(b){b.click();return 'clicked'}return 'none'})()"))
        time.sleep(7)

        for attempt in range(1, a.attempts + 1):
            ft = send("Page.getFrameTree")["result"]["frameTree"]

            def walk(node):
                yield node["frame"]
                for c in node.get("childFrames", []):
                    yield from walk(c)

            frames = list(walk(ft))
            mt = [f for f in frames if "mtcaptcha" in (f.get("url") or "")]
            print(f"\n=== attempt {attempt}: {len(frames)} frames, "
                  f"{len(mt)} mtcaptcha")
            print("main iframes:", ev(
                "JSON.stringify([...document.querySelectorAll('iframe')]"
                ".map(f=>({src:(f.src||'').slice(0,50),disp:getComputedStyle(f)"
                ".display,r:(()=>{const b=f.getBoundingClientRect();"
                "return [Math.round(b.x),Math.round(b.y),Math.round(b.width),"
                "Math.round(b.height)]})()})))"))
            if not mt:
                ev("(()=>{const b=[...document.querySelectorAll('button,a')]"
                   ".find(b=>/^download$/i.test((b.innerText||'').trim()));"
                   "if(b)b.click();return 1})()")
                time.sleep(6)
                continue
            f = mt[0]
            cid = ctx_for_frame(f["id"])
            print(f"frame={f['id'][:10]} ctx={cid} url={f['url'][:70]}")
            info = ev("""(()=>{
              const out=[];
              document.querySelectorAll('*').forEach(e=>{
                const r=e.getBoundingClientRect();
                out.push({t:e.tagName,id:e.id,cls:(e.className||'').toString().slice(0,40),
                  x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),
                  h:Math.round(r.height),txt:(e.innerText||'').trim().slice(0,30)});
              });
              return {n:out.length, body:(document.body.innerHTML||'').slice(0,1200),
                      els:out.filter(o=>o.w>0&&o.h>0)};
            })()""", ctx=cid)
            print(json.dumps(info, indent=1)[:3000])

            # try clicking the checkbox inside the child frame via JS
            print("click-in-frame:", ev("""(()=>{
              const cands=[...document.querySelectorAll('input[type=checkbox],div,label,span')]
                .filter(e=>{const r=e.getBoundingClientRect();return r.width>10&&r.height>10;});
              for(const e of cands){
                if(/check|verify|cb/i.test((e.id||'')+(e.className||''))){
                  e.click(); return 'clicked '+e.tagName+'#'+e.id+'.'+e.className;
                }}
              return 'none:'+cands.slice(0,6).map(e=>e.tagName+'#'+e.id).join(',');
            })()""", ctx=cid))

            for k in range(3):
                time.sleep(3)
                print(f"  status[{k}] (parent):", ev(
                    "(()=>{try{return window.mtcaptcha.getStatus()+'|'"
                    "+(window.mtcaptcha.getVerifiedToken()||'').slice(0,25)}"
                    "catch(e){return 'err'}})()"), " (frame):", ev(
                    "(()=>{try{return (window.mtcaptcha?window.mtcaptcha"
                    ".getStatus():'no-mt')}catch(e){return 'err'}})()", ctx=cid))
            shot(f"a{attempt}.png")
            tok = ev("(()=>{const e=document.querySelector('#mtcaptcha-verifiedtoken')"
                     ";return e?e.value.length:-1})()")
            print("token input length:", tok)
            if isinstance(tok, int) and tok > 20:
                print("TOKEN PRESENT")
                break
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
