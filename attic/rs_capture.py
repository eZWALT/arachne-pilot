#!/usr/bin/env python3
"""Renderosity: what does the REAL browser POST to /register, and what comes back?

Our curl POST always 302s to /register/confirmation-email but writes no row
(a duplicate username re-registers cleanly). So either we are missing a field the
browser sends, or the response differs. This captures the ground truth over CDP:
  * Network.requestWillBeSent / responseReceived for /register
  * every form field the page will actually submit (via new FormData(form))
  * any JSON/Location the server returns

  python tools/rs_capture.py --port 9336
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9336)
    ap.add_argument("--profile", default="/tmp/rscap")
    a = ap.parse_args()

    reap(a.port)
    shutil.rmtree(a.profile, ignore_errors=True)
    os.makedirs(a.profile, exist_ok=True)
    proc = subprocess.Popen(
        [CHROME, f"--remote-debugging-port={a.port}",
         f"--user-data-dir={a.profile}", "--no-first-run",
         "--no-default-browser-check", "--window-size=1280,900", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    import urllib.request, websocket
    ws_url = None
    for _ in range(60):
        try:
            for t in json.load(urllib.request.urlopen(
                    f"http://127.0.0.1:{a.port}/json", timeout=3)):
                if t.get("type") == "page":
                    ws_url = t["webSocketDebuggerUrl"]
                    break
            if ws_url:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not ws_url:
        print("no target"); return 1

    ws = websocket.create_connection(ws_url, timeout=90)
    n = [0]
    events = []

    def send(method, params=None, drain=1.2):
        n[0] += 1
        ws.send(json.dumps({"id": n[0], "method": method,
                            "params": params or {}}))
        end = time.time() + drain
        ws.settimeout(0.4)
        while time.time() < end:
            try:
                m = json.loads(ws.recv())
            except Exception:
                continue
            if m.get("id") == n[0]:
                return m
            if "method" in m:
                events.append(m)
        ws.settimeout(90)
        return {}

    def js(expr):
        r = send("Runtime.evaluate", {"expression": expr,
                                      "returnByValue": True,
                                      "awaitPromise": True})
        return r.get("result", {}).get("result", {}).get("value")

    send("Page.enable"); send("Runtime.enable"); send("Network.enable")
    send("Page.navigate", {"url": f"{BASE}/register"})
    time.sleep(9)

    # ---- every field the browser would really submit ----
    print("=== FormData as the browser sees it ===", flush=True)
    print(js("""(()=>{const f=document.querySelector('form[action$="/register"]');
      const out={};for(const [k,v] of new FormData(f).entries()){out[k]=String(v).slice(0,60)}
      return JSON.stringify({action:f.action,method:f.method,
        fields:Object.keys(out),tokenLen:(out._token||'').length,
        formTokenLen:(out.form_token||'').length},null,1)})()"""), flush=True)

    # ---- fill and submit natively, capturing the request ----
    js("""(()=>{const f=document.querySelector('form[action$="/register"]');
      const set=(n,v)=>{const e=f.querySelector('[name="'+n+'"]');if(!e)return;
        const d=Object.getOwnPropertyDescriptor(e.constructor.prototype,'value');
        d.set.call(e,v);['input','change','blur'].forEach(k=>e.dispatchEvent(new Event(k,{bubbles:true})));};
      set('name','Walter Sperid');set('username','cap'+Date.now().toString().slice(-6));
      set('birthday','1990-01-01');set('email','cap'+Date.now().toString().slice(-6)+'@euploading.com');
      set('password','Arachne#2026!Ludorum');set('password_confirmation','Arachne#2026!Ludorum');
      window.__reg=JSON.stringify(Object.fromEntries(new FormData(f)))})()""")
    events.clear()
    js("document.querySelector('form[action$=\"/register\"] button[type=submit]').click()")
    time.sleep(11)

    print("\n=== network: /register ===", flush=True)
    for e in events:
        p, m = e.get("params", {}), e.get("method", "")
        if m == "Network.requestWillBeSent" and "/register" in p.get("request", {}).get("url", ""):
            r = p["request"]
            print(f"  REQ {r.get('method')} {r.get('url')[:70]}")
            print(f"      postData: {(r.get('postData') or '')[:600]}")
            print(f"      headers : {json.dumps({k: v for k, v in r.get('headers', {}).items() if k.lower() in ('content-type','referer','origin','accept','x-requested-with')})}")
        if m == "Network.responseReceived" and "/register" in p.get("response", {}).get("url", ""):
            print(f"  RES {p['response'].get('status')} {p['response'].get('url','')[:70]}")
            print(f"      {json.dumps(p['response'].get('headers', {}))[:300]}")

    print("\n=== landed ===", flush=True)
    time.sleep(2)
    print(js("JSON.stringify({url:location.href,body:(document.documentElement.innerText||'').replace(/\\s+/g,' ').slice(0,300)})"), flush=True)

    send("Page.navigate", {"url": f"{BASE}/login"}); time.sleep(6)
    print("\n=== login form fields ===", flush=True)
    print(js("""(()=>{const f=document.querySelector('form[action$="/login"]');
      if(!f)return 'no form';const o={};for(const [k,v] of new FormData(f).entries())o[k]=String(v).slice(0,40);
      return JSON.stringify(o)})()"""), flush=True)
    print("[login page text]", js(
        "(document.documentElement.innerText||'').replace(/\\s+/g,' ').match(/.{0,80}(?:do not match|too many|attempt).{0,80}/i)||['clean']"),
        flush=True)

    ws.close(); reap(a.port)
    try: proc.terminate()
    except Exception: pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
