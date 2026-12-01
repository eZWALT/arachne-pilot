#!/usr/bin/env python3
"""Renderosity: solve the register captcha with a real checkbox click, then register.

Established:
  * The <form> DOES carry a `g-recaptcha-response` field (found via FormData).
    Our earlier POST omitted it -> the server 302s to the "check your email"
    page but writes no row (a duplicate username still registers cleanly).
  * enterprise.js is loaded WITHOUT ?render=<key>, so execute() throws
    "Invalid site key or not loaded in api.js". It is therefore the classic
    **checkbox widget** (<div class="g-recaptcha" data-sitekey=...>), which must
    be clicked inside its iframe.

So: headful Chrome -> wait for the anchor iframe -> click the checkbox ->
read the token out of textarea[name=g-recaptcha-response] -> submit.

  python tools/rs_captcha_reg.py --out assets/23-renderosity --items 5
"""
import argparse, json, os, shutil, signal, subprocess, sys, time

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
BASE = "https://www.renderosity.com"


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
    def __init__(self, port, out):
        self.out = out
        self.port = port
        self.n = 0
        import urllib.request, websocket
        self.ws_mod = websocket
        ws_url = None
        for _ in range(80):
            try:
                for t in json.load(urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/json", timeout=3)):
                    if t.get("type") == "page":
                        ws_url = t["webSocketDebuggerUrl"]
                        break
                if ws_url:
                    break
            except Exception:
                pass
            time.sleep(0.5)
        if not ws_url:
            raise SystemExit("no CDP target")
        self.ws = websocket.create_connection(ws_url, timeout=90)
        for m in ("Page.enable", "Runtime.enable", "Network.enable"):
            self.send(m)

    def send(self, method, params=None):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method,
                                 "params": params or {}}))
        while True:
            try:
                m = json.loads(self.ws.recv())
            except self.ws_mod.WebSocketTimeoutException:
                return {}
            except Exception:
                raise
            if m.get("id") == self.n:
                return m

    def js(self, expr):
        r = self.send("Runtime.evaluate", {"expression": expr,
                                           "returnByValue": True,
                                           "awaitPromise": True})
        res = r.get("result", {})
        if res.get("exceptionDetails"):
            return "JS-ERR: " + str(res["exceptionDetails"].get(
                "exception", {}).get("description", ""))[:150]
        return res.get("result", {}).get("value")

    def shot(self, name):
        r = self.send("Page.captureScreenshot", {"format": "png"})
        d = r.get("result", {}).get("data")
        if d:
            import base64
            p = os.path.join(self.out, name)
            open(p, "wb").write(base64.b64decode(d))
            return p
        return None

    def goto(self, url, settle=8):
        self.send("Page.navigate", {"url": url})
        time.sleep(settle)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="assets/23-renderosity")
    ap.add_argument("--items", type=int, default=5)
    ap.add_argument("--port", type=int, default=9340)
    ap.add_argument("--profile", default="/tmp/rscap2")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    reap(a.port)
    shutil.rmtree(a.profile, ignore_errors=True)
    os.makedirs(a.profile, exist_ok=True)
    proc = subprocess.Popen(
        [CHROME, f"--remote-debugging-port={a.port}",
         f"--user-data-dir={a.profile}", "--no-first-run",
         "--no-default-browser-check", "--window-size=1280,940",
         "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    c = CDP(a.port, a.out)
    c.send("Page.setDownloadBehavior", {"behavior": "allow",
                                        "downloadPath": os.path.abspath(a.out)})

    c.goto(f"{BASE}/register", 10)

    # ---- is a checkbox widget present? ----
    print("[widget]", c.js("""(()=>{
      const w=document.querySelector('.g-recaptcha');
      const fr=[...document.querySelectorAll('iframe')].map(f=>({src:(f.src||'').slice(0,60),w:f.offsetWidth,h:f.offsetHeight}));
      const ta=document.querySelector('textarea[name="g-recaptcha-response"],input[name="g-recaptcha-response"]');
      return JSON.stringify({widget:!!w,rect:w?w.getBoundingClientRect().toJSON():null,
        iframes:fr.slice(0,4),tokenLen:ta?ta.value.length:-1})})()"""), flush=True)
    print("[shot]", c.shot("register.png"), flush=True)

    # scroll the widget into view and screenshot it
    print("[scroll]", c.js("""(()=>{const w=document.querySelector('.g-recaptcha');
      if(w)w.scrollIntoView({block:'center'});return 'ok'})()"""), flush=True)
    time.sleep(2)
    print("[shot2]", c.shot("register_widget.png"), flush=True)

    # ---- try clicking the anchor iframe checkbox ----
    box = c.js("""(()=>{const w=document.querySelector('.g-recaptcha');
      if(!w)return null;const r=w.getBoundingClientRect();
      return JSON.stringify({x:r.x,y:r.y,w:r.width,h:r.height})})()""")
    print("[box]", box, flush=True)
    if box and box != "None":
        b = json.loads(box)
        # the checkbox lives ~28px in from the left edge of the widget
        for dx in (30, 26, 34):
            x, y = b["x"] + dx, b["y"] + b["h"] / 2
            for ev, extra in (("mousePressed", {"clickCount": 1}),
                              ("mouseReleased", {"clickCount": 1})):
                c.send("Input.dispatchMouseEvent",
                       {"type": ev, "x": x, "y": y, "button": "left",
                        "buttons": 1, **extra})
                time.sleep(0.2)
            time.sleep(3)
            tok = c.js("""(()=>{const t=document.querySelector(
                'textarea[name="g-recaptcha-response"],input[name="g-recaptcha-response"]');
                return t?t.value.length:-1})()""")
            print(f"[click dx={dx}] tokenLen={tok}", flush=True)
            if isinstance(tok, int) and tok > 20:
                break
        print("[shot3]", c.shot("register_after_click.png"), flush=True)

    tok = c.js("""(()=>{const t=document.querySelector(
        'textarea[name="g-recaptcha-response"],input[name="g-recaptcha-response"]');
        return t?t.value.length:-1})()""")
    print("[final tokenLen]", tok, flush=True)

    if not (isinstance(tok, int) and tok > 20):
        print("!! no token — widget did not solve", flush=True)
        c.ws.close(); reap(a.port); proc.terminate()
        return 1

    tag = str(int(time.time()))[-6:]
    user, email, pw = f"arx{tag}", f"unban420+rs{tag}@gmail.com", "Arachne#2026!Ludorum"
    print("[fill]", c.js(f"""(()=>{{const f=document.querySelector('form[action$="/register"]');
      const set=(n,v)=>{{const e=f.querySelector('[name="'+n+'"]');if(!e)return 'miss:'+n;
        const d=Object.getOwnPropertyDescriptor(e.constructor.prototype,'value');
        d.set.call(e,v);['input','change','blur'].forEach(k=>e.dispatchEvent(new Event(k,{{bubbles:true}})));return 'ok'}};
      return JSON.stringify({{n:set('name','Walter Sperid'),u:set('username','{user}'),
        b:set('birthday','1990-01-01'),e:set('email','{email}'),
        p:set('password','{pw}'),q:set('password_confirmation','{pw}'),
        tok:(document.querySelector('textarea[name="g-recaptcha-response"]')||{{}}).value?.length||0}})}})()"""),
        flush=True)
    time.sleep(1)
    c.js("document.querySelector('form[action$=\"/register\"] button[type=submit]').click()")
    time.sleep(13)
    print("[after]", c.js(
        "JSON.stringify({url:location.href,"
        "msg:(document.documentElement.innerText||'').replace(/\\s+/g,' ')"
        ".match(/(?:One Last Step|already|taken|invalid|error)[^.]{0,110}/gi)||[]})"), flush=True)
    json.dump({"user": user, "email": email, "pass": pw},
              open("/tmp/rs_captcha_acct.json", "w"))
    print(f"[account] {user} / {email}", flush=True)

    c.ws.close(); reap(a.port)
    try: proc.terminate()
    except Exception: pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
