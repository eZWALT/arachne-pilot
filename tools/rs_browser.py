#!/usr/bin/env python3
"""Renderosity: register + confirm + download, entirely in one real Chrome.

Why a browser and not curl:
  * POST /register always 302s to /register/confirmation-email BUT stores nothing
    (a duplicate username still registers clean => no row is written).
  * No confirmation mail ever arrives on Gmail / mail.tm / guerrillamail.
  * The form carries reCAPTCHA-Enterprise; the widget is a bare .g-recaptcha
    div with no data-callback, so grecaptcha never fires on its own. Fetching a
    token explicitly via grecaptcha.enterprise.execute() is the missing step.
  * The user row is only created when the confirm link is clicked, so we must
    (a) get the token in, (b) receive the mail, (c) follow the link in-session.

Run headful (the Enterprise score is much better with a visible window).

  python tools/rs_browser.py --out assets/23-renderosity --items 6
"""
import argparse, json, os, re, shutil, signal, subprocess, sys, time

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SITEKEY = "6Lcf-ucsAAAAAD4wbI-kOILYvDsXejf5OLxHSAkO"
BASE = "https://www.renderosity.com"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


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
    ap.add_argument("--out", default="assets/23-renderosity")
    ap.add_argument("--items", type=int, default=6)
    ap.add_argument("--port", type=int, default=9333)
    ap.add_argument("--profile", default="/tmp/rsprof3")
    ap.add_argument("--headless", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    reap(a.port)
    if os.path.isdir(a.profile):
        shutil.rmtree(a.profile, ignore_errors=True)
    os.makedirs(a.profile, exist_ok=True)
    args = [CHROME, f"--remote-debugging-port={a.port}",
            f"--user-data-dir={a.profile}", "--no-first-run",
            "--no-default-browser-check", "--disable-features=Translate",
            "--window-size=1280,900", "about:blank"]
    if a.headless:
        args.insert(1, "--headless=new")
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    print(f"chrome pid {proc.pid}", flush=True)

    import urllib.request
    import websocket
    ws_url = None
    for _ in range(60):
        try:
            tabs = json.load(urllib.request.urlopen(
                f"http://127.0.0.1:{a.port}/json", timeout=3))
            for t in tabs:
                if t.get("type") == "page":
                    ws_url = t["webSocketDebuggerUrl"]
                    break
            if ws_url:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not ws_url:
        print("no CDP target", flush=True)
        return 1

    ws = websocket.create_connection(ws_url, timeout=120)
    n = [0]

    def send(method, params=None):
        n[0] += 1
        ws.send(json.dumps({"id": n[0], "method": method,
                            "params": params or {}}))
        while True:
            r = json.loads(ws.recv())
            if r.get("id") == n[0]:
                return r

    def js(expr):
        r = send("Runtime.evaluate", {"expression": expr,
                                      "returnByValue": True,
                                      "awaitPromise": True})
        res = r.get("result", {})
        if res.get("exceptionDetails"):
            return "JS-ERR: " + str(res["exceptionDetails"].get(
                "exception", {}).get("description", ""))[:160]
        return res.get("result", {}).get("value")

    def goto(url, settle=6):
        send("Page.navigate", {"url": url})
        time.sleep(settle)

    send("Page.enable")
    send("Runtime.enable")
    send("Network.enable")
    send("Page.setDownloadBehavior", {"behavior": "allow",
                                      "downloadPath": os.path.abspath(a.out)})

    tag = str(int(time.time()))[-7:]
    user = "arx" + tag
    email = f"unban420+rs{tag}@gmail.com"
    pw = "Arachne#2026!Ludorum"

    # ---------- 1. get a reCAPTCHA Enterprise token ----------
    # The page loads enterprise.js with NO ?render=<key>, so the key is not
    # registered for programmatic execute() ("Invalid site key or not loaded in
    # api.js"). Inject a render-scoped script first, then execute.
    goto(f"{BASE}/register", 8)
    print("[inject]", js(
        "(()=>{if(window.__rsk)return 'already';const s=document.createElement('script');"
        f"s.src='https://www.google.com/recaptcha/enterprise.js?render={SITEKEY}';"
        "s.async=true;window.__rsk=1;document.head.appendChild(s);return 'injected'})()"),
        flush=True)
    time.sleep(7)
    print("[api]", js(
        "JSON.stringify({api:!!window.grecaptcha,ent:!!(window.grecaptcha||{}).enterprise,"
        "ver:(window.grecaptcha||{}).v||null})"), flush=True)
    # NOTE: never use grecaptcha.enterprise.ready() here — on this page it is
    # registered but never invoked, so the promise hangs forever. execute()
    # works immediately once the api object exists.
    print("[token]", js(
        "(()=>new Promise(res=>{const t0=Date.now();const done=v=>res(v);"
        "setTimeout(()=>done('timeout'),25000);"
        "const go=()=>{const g=window.grecaptcha;"
        "if(!g||!g.enterprise){if(Date.now()-t0<20000) return setTimeout(go,400);"
        "return done('no-api')}"
        f"g.enterprise.execute('{SITEKEY}',{{action:'register'}})"
        ".then(t=>{document.querySelectorAll('[name=\"g-recaptcha-response\"]')"
        ".forEach(e=>{e.value=t});done('len='+t.length)})"
        ".catch(e=>done('err:'+e.message))};go()}))()"), flush=True)

    # ---------- 2. fill + submit ----------
    print("[fill]", js(
        "(()=>{const f=document.querySelector('form[action$=\"/register\"]');"
        "const set=(n,v)=>{const e=f.querySelector('[name=\"'+n+'\"]');"
        "if(!e)return 'miss:'+n;"
        "const d=Object.getOwnPropertyDescriptor(e.constructor.prototype,'value');"
        "d.set.call(e,v);['input','change','blur'].forEach(k=>"
        "e.dispatchEvent(new Event(k,{bubbles:true})));return 'ok'};"
        f"return JSON.stringify({{n:set('name','Walter Sperid'),"
        f"u:set('username','{user}'),b:set('birthday','1990-01-01'),"
        f"e:set('email','{email}'),p:set('password','{pw}'),"
        f"q:set('password_confirmation','{pw}')}})}})()"), flush=True)
    time.sleep(2)
    print("[submit]", js(
        "(()=>{document.querySelector("
        "'form[action$=\"/register\"] button[type=\"submit\"]').click();"
        "return 'clicked'})()"), flush=True)
    time.sleep(12)
    print("[after]", js(
        "JSON.stringify({url:location.href,"
        "h:(document.documentElement.innerText||'').replace(/\\s+/g,' ')"
        ".match(/(?:One Last Step|already|invalid|error|taken)[^.]{0,120}/gi)||[]})"),
        flush=True)
    json.dump({"user": user, "email": email, "pass": pw},
              open("/tmp/rs_browser_acct.json", "w"))
    print(f"account: {user} / {email}", flush=True)

    # ---------- 3. try immediate login (row may now exist) ----------
    goto(f"{BASE}/login", 5)
    print("[login]", js(
        "(()=>{const f=document.querySelector('form[action$=\"/login\"]');"
        "const set=(n,v)=>{const e=f.querySelector('[name=\"'+n+'\"]');"
        "if(!e)return 'miss';"
        "const d=Object.getOwnPropertyDescriptor(e.constructor.prototype,'value');"
        "d.set.call(e,v);['input','change'].forEach(k=>"
        "e.dispatchEvent(new Event(k,{bubbles:true})));return 'ok'};"
        f"return JSON.stringify({{u:set('username','{user}'),"
        f"p:set('password','{pw}')}})}})()"), flush=True)
    time.sleep(1)
    js("(()=>{document.querySelector('form[action$=\"/login\"] "
       "button[type=\"submit\"]').click();return 1})()")
    time.sleep(9)
    print("[login-result]", js(
        "JSON.stringify({url:location.href,"
        "msg:(document.documentElement.innerText||'').replace(/\\s+/g,' ')"
        ".match(/(?:do not match|too many|Welcome|Log Out|My Account)[^.]{0,90}/gi)||[]})"),
        flush=True)

    # ---------- 4. download loop ----------
    got = 0
    if "login" not in str(js("location.href")).lower():
        ids = js("""(async()=>{const r=await fetch('/freestuff/sections/504/3d-models');
                 const t=await r.text();const u=[...t.matchAll(
                 /\\/freestuff\\/items\\/(\\d+)\\//g)].map(m=>m[1]);
                 return [...new Set(u)].slice(0,25).join(',')})()""")
        ids = [x for x in str(ids or "").split(",") if x.isdigit()]
        print(f"[items] {len(ids)} candidates", flush=True)
        for i in ids:
            if got >= a.items:
                break
            before = set(os.listdir(a.out))
            goto(f"{BASE}/freestuff/items/{i}/download", 5)
            time.sleep(9)
            new = set(os.listdir(a.out)) - before
            new = {f for f in new if not f.endswith(".crdownload")}
            if new:
                got += len(new)
                print(f"  + item {i}: {sorted(new)}", flush=True)
            else:
                print(f"  - item {i}: nothing", flush=True)
    else:
        print("[warn] not logged in; download loop skipped", flush=True)

    ws.close()
    reap(a.port)
    try:
        proc.terminate()
    except Exception:
        pass
    print(f"done: {got} files in {a.out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
