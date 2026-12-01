#!/usr/bin/env python3
"""Load a page, run JS in the MAIN frame and in every cross-origin iframe,
and report element geometry. Purpose-built for MTCaptcha's widget iframe.

Usage: iframe_probe.py URL --profile DIR --out DIR --click-dl
"""
import argparse, json, os, signal, subprocess, sys, tempfile, time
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
    ap.add_argument("--out", default="/tmp/ifp")
    ap.add_argument("--profile", default=None)
    ap.add_argument("--wait", type=float, default=10)
    ap.add_argument("--click-dl", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    profile = a.profile or tempfile.mkdtemp(prefix="ifp-")
    port = 9200 + (os.getpid() % 300)
    flags = [CHROME, f"--remote-debugging-port={port}",
             f"--user-data-dir={profile}", "--no-first-run",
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
        i = [0]
        events = []

        def send(m, p=None, wait_id=True):
            i[0] += 1
            ws.send(json.dumps({"id": i[0], "method": m, "params": p or {}}))
            while True:
                r = json.loads(ws.recv())
                if "method" in r:
                    events.append(r)
                if r.get("id") == i[0]:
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
                    "exception", {}).get("description", ""))[:150]
            return res.get("result", {}).get("value")

        send("Page.enable")
        send("Runtime.enable")
        send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        send("Page.navigate", {"url": a.url})
        time.sleep(a.wait)
        ev("(()=>{const b=[...document.querySelectorAll('button')]"
           ".find(x=>/^AGREE$/i.test((x.innerText||'').trim()));if(b)b.click()"
           ";return 1})()")
        time.sleep(2)
        if a.click_dl:
            ev("(()=>{const b=[...document.querySelectorAll('button,a')]"
               ".find(b=>/^download$/i.test((b.innerText||'').trim()));"
               "if(b){b.click();return 'clicked'}return 'none'})()")
            time.sleep(8)

        # frame tree
        ft = send("Page.getFrameTree")["result"]["frameTree"]

        def flatten(node, depth=0):
            yield node["frame"], depth
            for c in node.get("childFrames", []):
                yield from flatten(c, depth + 1)

        frames = list(flatten(ft))
        print(f"frames: {len(frames)}")
        # collect execution contexts
        contexts = {}
        for e in events:
            if e.get("method") == "Runtime.executionContextCreated":
                c = e["params"]["context"]
                contexts[c["id"]] = (c.get("auxData", {}).get("frameId"),
                                     c["name"],
                                     c.get("origin", ""))
        print(f"contexts: {len(contexts)}")
        for cid, (fid, name, origin) in contexts.items():
            print(f"  ctx {cid} frame={fid[:8]} name={name!r} origin={origin}")

        for f, depth in frames:
            fid = f["id"]
            print(f"\n--- frame {fid[:10]} url={f.get('url','')[:90]}")
            for cid, (cfid, name, origin) in contexts.items():
                if cfid != fid:
                    continue
                info = ev("""(()=>{
                  const out=[];
                  document.querySelectorAll('*').forEach(e=>{
                    const r=e.getBoundingClientRect();
                    if(r.width>0&&r.height>0){
                      out.push({tag:e.tagName,id:e.id,cls:(e.className||'').toString().slice(0,30),
                                x:Math.round(r.x),y:Math.round(r.y),
                                w:Math.round(r.width),h:Math.round(r.height),
                                txt:(e.innerText||'').slice(0,25)});
                    }});
                  return {n:document.querySelectorAll('*').length,
                          html:document.body?document.body.innerHTML.slice(0,300):'',
                          els:out.slice(0,25)};
                })()""", ctx=cid)
                print(json.dumps(info, indent=1)[:2500])

        open(os.path.join(a.out, "page.html"), "w").write(
            ev("document.documentElement.outerHTML") or "")
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
        reap(port)
        time.sleep(0.3)
        if not a.profile:
            import shutil
            shutil.rmtree(profile, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
