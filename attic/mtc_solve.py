#!/usr/bin/env python3
"""CGTrader MTCaptcha solver (verified recipe).

Findings this implements:
  * `getchallenge.json` returns challenge.textChlg.textlen -> the EXACT
    number of characters to type. OCR guesses lengths badly, so we force it.
  * The widget keeps its own `inputText` buffer, synced from a real
    `keypress`; it strips everything outside [a-z0-9$] and lowercases. It
    auto-solves on `keyup` once that buffer length >= anslen.
  * `#mtcap-statusbutton-1` is a REFRESH (get new captcha) button. Clicking
    it after typing destroys the answer.

So: read textlen, OCR to that length, type with real key events, wait.

Usage: mtc_solve.py ITEMURL --profile DIR --out DIR [--tries N]
"""
import argparse, base64, json, os, re, signal, subprocess, sys, threading, time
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
        self.url = url
        self.ws = websocket.create_connection(url, timeout=180,
                                             max_size=256 << 20)
        self.n = 0
        self.pend = {}
        self.evs = []
        self.lk = threading.Lock()
        self.dead = False
        threading.Thread(target=self._rd, daemon=True).start()

    def _rd(self):
        while True:
            try:
                m = json.loads(self.ws.recv())
            except Exception:
                self.dead = True
                return
            if "id" in m:
                with self.lk:
                    self.pend[m["id"]] = m
            else:
                self.evs.append(m)

    def send(self, method, params=None, sid=None, timeout=90):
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
            return "ERR:" + str(res["exceptionDetails"])[:250]
        return res.get("result", {}).get("value")


CAPJS = r"""(()=>{window.__CAP=[];
  const OX=XMLHttpRequest.prototype.open, OS=XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open=function(m,u){this.__u=u;return OX.apply(this,arguments)};
  XMLHttpRequest.prototype.send=function(){
    this.addEventListener('load',function(){try{
      const t=this.responseText;
      if(t&&t.indexOf('textlen')>=0) window.__CAP.push(t);}catch(e){}});
    return OS.apply(this,arguments)};
  return 'ok'})()"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out", default="/tmp/ms")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--tries", type=int, default=6)
    ap.add_argument("--wait-answer", type=float, default=0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    port = 9180 + (os.getpid() % 60)
    proc = subprocess.Popen(
        [CHROME, f"--remote-debugging-port={port}",
         f"--user-data-dir={a.profile}", "--no-first-run",
         "--no-default-browser-check", "--disable-extensions",
         "--disable-backgrounding-occluded-windows",
         "--disable-renderer-backgrounding",
         "--disable-background-timer-throttling",
         "--use-angle=metal", "--mute-audio",
         "--window-size=1280,960", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)
    try:
        tabs = None
        for _ in range(240):
            try:
                tabs = json.load(urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/json/list", timeout=2))
                if tabs:
                    break
            except Exception:
                pass
            time.sleep(0.25)
        page = next(t for t in tabs if t.get("type") == "page")
        c = C(page["webSocketDebuggerUrl"].replace("localhost", "127.0.0.1")
              .replace("ws://127.0.0.1/", f"ws://127.0.0.1:{port}/"))
        c.send("Page.enable"); c.send("Runtime.enable")
        c.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        c.send("Page.navigate", {"url": a.url})
        time.sleep(11)
        print("url:", c.js("location.href"))
        c.js("(()=>{const b=[...document.querySelectorAll('button')]"
             ".find(x=>/^AGREE$/i.test((x.innerText||'').trim()));"
             "if(b)b.click();return 1})()")
        time.sleep(2)
        print("dl:", c.js("(()=>{const b=[...document.querySelectorAll("
                          "'button,a')].find(b=>/^download$/i"
                          ".test((b.innerText||'').trim()));"
                          "if(b){b.click();return 'clicked'}return 'none'})()"))
        time.sleep(9)

        def frame_sid():
            tg = c.send("Target.getTargets")["result"]["targetInfos"]
            mt = [t for t in tg if "mtcaptcha" in (t.get("url") or "")]
            if not mt:
                return None
            return c.send("Target.attachToTarget",
                          {"targetId": mt[0]["targetId"], "flatten": True}
                          )["result"]["sessionId"]

        sid = frame_sid()
        if not sid:
            print("no captcha frame")
            return 1
        c.send("Runtime.enable", {}, sid=sid)
        time.sleep(1)
        print("hook:", c.js(CAPJS, sid=sid))

        def click_status():
            g = c.js("""(()=>{const e=document.querySelector('#mtcap-statusbutton-1');
              if(!e)return null;const r=e.getBoundingClientRect();
              return {x:r.x+r.width/2,y:r.y+r.height/2};})()""", sid=sid)
            if not g:
                return None
            for t, b in (("mouseMoved", 0), ("mousePressed", 1),
                         ("mouseReleased", 0)):
                c.send("Input.dispatchMouseEvent",
                       {"type": t, "x": g["x"], "y": g["y"],
                        "button": "left", "buttons": b,
                        "clickCount": 1 if t != "mouseMoved" else 0}, sid=sid)
                time.sleep(0.15)
            return g

        def frame_text():
            t = c.js("(document.body.innerText||'')"
                     ".replace(/\\s+/g,' ').slice(0,140)", sid=sid)
            return t if isinstance(t, str) else ""

        def token_len():
            v = c.js("(()=>{const e=document.querySelector("
                     "'.mtcaptcha-verifiedtoken,#mtcaptcha-verifiedtoken');"
                     "return e?(e.getAttribute('value')||e.value||'').length:-1})()")
            return v if isinstance(v, int) else -1

        def read_textlen(clear=True):
            caps = c.js("JSON.stringify(window.__CAP||[])", sid=sid)
            want = None
            try:
                for body in json.loads(caps or "[]"):
                    m = re.search(r'"textlen"\s*:\s*(\d+)', body)
                    if m:
                        want = int(m.group(1))
            except Exception:
                pass
            if clear:
                c.js("window.__CAP=[]", sid=sid)
            return want

        def grab(tag):
            """Save the 350x100 challenge image (not the 550x550 logo)."""
            for _ in range(8):
                img = c.js("""(()=>{const e=document.getElementById(
                  'mtcap-image-nocss-1');
                  if(e&&e.naturalWidth>100)return e.src;
                  const cand=[...document.querySelectorAll('img')]
                    .filter(x=>x.naturalWidth>100&&x.naturalWidth<600);
                  return cand.length?cand[0].src:'';})()""", sid=sid)
                if isinstance(img, str) and img.startswith("data:image"):
                    try:
                        b = base64.b64decode(img.split(",", 1)[1])
                    except Exception:
                        b = b""
                    if len(b) > 2000:
                        p = os.path.join(a.out, f"challenge_{tag}.png")
                        open(p, "wb").write(b)
                        print("challenge", tag, len(b), "bytes")
                        return p
                time.sleep(1)
            return None

        def type_answer(ans):
            tid = "mtcap-inputtext-1"
            c.js(f"(()=>{{const e=document.getElementById('{tid}');"
                 "e.focus();e.value='';return 1})()", sid=sid)
            for _ in range(4):
                for ty in ("keyDown", "keyUp"):
                    c.send("Input.dispatchKeyEvent",
                           {"type": ty, "key": "Backspace",
                            "windowsVirtualKeyCode": 8,
                            "nativeVirtualKeyCode": 8}, sid=sid)
                time.sleep(0.08)
            for ch in ans:
                vk = ord(ch.upper())
                c.send("Input.dispatchKeyEvent",
                       {"type": "keyDown", "key": ch,
                        "windowsVirtualKeyCode": vk,
                        "nativeVirtualKeyCode": vk}, sid=sid)
                c.send("Input.dispatchKeyEvent",
                       {"type": "char", "key": ch, "text": ch,
                        "unmodifiedText": ch,
                        "windowsVirtualKeyCode": vk,
                        "nativeVirtualKeyCode": vk}, sid=sid)
                c.send("Input.dispatchKeyEvent",
                       {"type": "keyUp", "key": ch,
                        "windowsVirtualKeyCode": vk,
                        "nativeVirtualKeyCode": vk}, sid=sid)
                time.sleep(0.1)
            return c.js("document.getElementById('mtcap-inputtext-1').value",
                        sid=sid)

        tok = None
        click_status()
        time.sleep(6)
        print("frame:", frame_text())

        for attempt in range(1, a.tries + 1):
            print(f"\n=== attempt {attempt} ===")
            want = read_textlen()
            print("textlen:", want)
            p = grab(str(attempt))
            if not p:
                print("no challenge image")
                break
            ans = ""
            ap_ = os.path.join(a.out, "answer.txt")
            if attempt == 1 and a.wait_answer:
                for _ in range(int(a.wait_answer)):
                    if os.path.exists(ap_):
                        break
                    time.sleep(1)
            if os.path.exists(ap_):
                ans = open(ap_).read().strip()
                print("manual answer:", ans)
            if not ans:
                cmd = [sys.executable, "/Users/ezwalt/SPERIDLABS/ludorum-pb-monitor/arachne-hack-pilot/tools/chal_ocr.py", p,
                       os.path.join(a.out, f"chalocr{attempt}")]
                if want:
                    cmd.append(str(want))
                out = subprocess.run(cmd, capture_output=True, text=True,
                                     timeout=300).stdout
                print(out[-420:])
                m = re.search(r"ANSWER:\s*([A-Za-z0-9]+)", out)
                ans = m.group(1) if m else ""
            if not ans:
                print("no usable answer")
                break
            got = type_answer(ans)
            print("typed:", repr(got), "want", ans)
            ok = False
            for k in range(12):
                time.sleep(1.5)
                pt = token_len()
                ft = frame_text()
                print(f"   {1.5*(k+1):4.1f}s tok={pt} | {ft}")
                if isinstance(pt, int) and pt > 20:
                    ok = True
                    break
                if "incorrect" in ft.lower() or "failed" in ft.lower():
                    break
            if ok:
                tok = c.js("(()=>{const e=document.querySelector("
                           "'.mtcaptcha-verifiedtoken,#mtcaptcha-verifiedtoken');"
                           "return e?(e.getAttribute('value')||e.value):null})()")
                print("TOKEN LEN:", len(tok or ""))
                open(os.path.join(a.out, "token.txt"), "w").write(str(tok))
                break
            read_textlen(clear=True)

        r = c.send("Page.captureScreenshot", {"format": "png"})
        open(os.path.join(a.out, "after.png"), "wb").write(
            base64.b64decode(r["result"]["data"]))
        if not tok:
            print("NO TOKEN")
            return 1

        item_id = c.js(r"""(()=>{
          const h=document.documentElement.innerHTML;
          const m=h.match(/"item[_-]?id"\s*:\s*(\d+)/i)
               || h.match(/\/items\/(\d+)/)
               || location.pathname.match(/[/-](\d{5,})(?:[/?#]|$)/);
          return m?m[1]:null;})()""")
        print("item id:", item_id)
        api = c.js("""(async()=>{
          const r=await fetch('/items/%s/can-download-item-files',{
            headers:{'accept':'application/json, text/plain, */*',
                     'x-requested-with':'XMLHttpRequest'},
            credentials:'include'});
          const t=await r.text();
          return JSON.stringify({status:r.status, body:t.slice(0,1500)});})()"""
                    % item_id)
        print("api:", api)
        open(os.path.join(a.out, "api.json"), "w").write(str(api))

        urls = []
        try:
            b = json.loads(json.loads(api)["body"])

            def walk(o):
                if isinstance(o, str) and o.startswith("http"):
                    urls.append(o)
                elif isinstance(o, dict):
                    for v in o.values():
                        walk(v)
                elif isinstance(o, list):
                    for v in o:
                        walk(v)
            walk(b)
        except Exception as e:
            print("parse api failed:", e)
        print("candidate urls:", urls[:6])
        for u in urls[:5]:
            ext = os.path.splitext(u.split("?")[0])[1] or ".bin"
            b64 = c.js("""(async()=>{const r=await fetch(%s,{credentials:'include'});
              const buf=await r.arrayBuffer();const u8=new Uint8Array(buf);
              let s='';const CH=0x8000;
              for(let i=0;i<u8.length;i+=CH)
                s+=String.fromCharCode.apply(null,u8.subarray(i,i+CH));
              return btoa(s);})()""" % json.dumps(u))
            if not isinstance(b64, str) or len(b64) < 100:
                print("dl failed", u, str(b64)[:150])
                continue
            raw = base64.b64decode(b64)
            print("downloaded", u, len(raw), "bytes head", raw[:8])
            if raw[:2] == b"PK" or raw[:6] == b"Rar!\x1a\x07\x00" or \
                    raw[:8] == b"Rar!\x1a\x07\x01\x00":
                p = os.path.join(a.out, "download" + ext)
                open(p, "wb").write(raw)
                print("SAVED", p, len(raw))
                open(os.path.join(a.out, "download_url.txt"), "w").write(u)
                break
            else:
                open(os.path.join(a.out, "candidate_bad.bin"), "wb").write(raw)
                print("not an archive; head:", raw[:160])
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
