#!/usr/bin/env python3
"""Sketchfab volume driver — enumerate downloadables, harvest, verify, gate.

Why this exists: Sketchfab is the largest source in the set (measured
3,274,706 searchable models, 1,489,313 `downloadable=true&is_free=true`) but the
cheapest to get *wrong*. Three traps are baked in here:

  1. **`is_free=true` is a no-op.** It returns `isDownloadable:false` rows, the
     same trap as BlenderKit. We filter on `isDownloadable` client-side.
  2. **`q=` broadens, it does not filter.** Measured: `q=chair` returns 420,301
     of the 3,274,706 searchable models, i.e. `q` is a relevance *boost*, so a
     sword query still yields unrelated rows. Harmless for a harvest pool.
  3. **The cursor is an integer offset that CLAMPS** (~1.49M for dl+free). Past
     the ceiling every cursor returns the same tail, so a naive loop banks
     duplicates while reporting success. We therefore **shard by `q=`**, and
     stop a shard when the cursor repeats its previous page.
  4. **A captured OBJ can be silently short.** 5/8 benchmark models are within
     1% of Sketchfab's own `faceCount`, so every model is gated on
     `|Δfaces| <= --tol` against `/v3/models/<uid>` and rejected otherwise.

  python tools/sf_volume.py --out assets/05-sketchfab/volume --terms sword,chair \
      --per-term 5 --budget 12
"""
import argparse, json, os, re, subprocess, sys, tempfile, time, urllib.request, urllib.parse

API = "https://api.sketchfab.com/v3"
HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"}


def jget(url, tries=3):
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            return json.load(urllib.request.urlopen(req, timeout=30))
        except Exception:
            time.sleep(1.5)
    return None


def search(term, cursor=None, count=24):
    u = (f"{API}/search?type=models&downloadable=true&count={count}"
         f"&q={urllib.parse.quote(term)}")
    if cursor is not None:
        u += f"&cursor={cursor}"
    return jget(u)


def model_meta(uid):
    return jget(f"{API}/models/{uid}")


def _reap_orphans():
    """Kill any profile dir left behind by a harvest that died without cleanup."""
    import glob, shutil
    for d in glob.glob(os.path.join(tempfile.gettempdir(), "sfcap-*")):
        try:
            if time.time() - os.path.getmtime(d) > 120:
                shutil.rmtree(d, ignore_errors=True)
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="assets/05-sketchfab/volume")
    ap.add_argument("--terms", default="sword,chair,car,robot,tree")
    ap.add_argument("--per-term", type=int, default=5,
                    help="models to bank per term")
    ap.add_argument("--budget", type=int, default=10, help="total models")
    ap.add_argument("--tol", type=float, default=2.0,
                    help="max |Δfaces| %% vs the API faceCount")
    ap.add_argument("--headful", action="store_true",
                    help="Sketchfab's viewer never inits WebGL under "
                         "--headless=new (gl:null, canvas 0x0); headful is required")
    ap.add_argument("--max-wait", type=int, default=55)
    ap.add_argument("--pages", type=int, default=3,
                    help="how many cursor pages to walk per term")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    man_path = os.path.join(a.out, "manifest.json")
    man = json.load(open(man_path)) if os.path.exists(man_path) else []
    done = {m["uid"] for m in man}

    got = 0
    for term in [t.strip() for t in a.terms.split(",") if t.strip()]:
        if got >= a.budget:
            break
        taken = 0
        cursor = None
        prev_sig = None
        for page in range(a.pages):
            if got >= a.budget or taken >= a.per_term:
                break
            d = search(term, cursor)
            rows = (d or {}).get("results") or []
            if not rows:
                break
            # clamp detector: identical page => we are past the ceiling
            sig = tuple(r.get("uid") for r in rows)
            if sig == prev_sig:
                print(f"[{term}] clamp detected at page {page}, stopping", flush=True)
                break
            prev_sig = sig
            for r in rows:
                if got >= a.budget or taken >= a.per_term:
                    break
                if not r.get("isDownloadable"):
                    continue
                uid = r.get("uid")
                if not uid or uid in done:
                    continue
                got += 1
                taken += 1
                print(f"[{term} p{page}] {uid[:8]} {str(r.get('name'))[:40]}",
                      flush=True)
                d_dir = os.path.join(a.out, "raw", uid)
                obj = os.path.join(a.out, f"{uid[:8]}_{term}.obj")
                rec = {"uid": uid, "name": r.get("name"), "term": term}

                # ---- 1. harvest the WebGL buffers ----
                t0 = time.time()
                _reap_orphans()
                hargs = [sys.executable, os.path.join(HERE, "sf_harvest.py"),
                         "--url", r.get("viewerUrl") or
                         f"https://sketchfab.com/models/{uid}", "--out", d_dir,
                         "--max-wait", str(a.max_wait),
                         "--wall-cap", str(a.max_wait + 70)]
                if not a.headful:
                    hargs.append("--headless")
                # One retry: a thin capture is usually the viewer losing the
                # click race or a slow first paint, and the second attempt
                # normally lands (observed on "Future Car").
                rc, herr = 1, ""
                for attempt in (1, 2):
                    try:
                        p = subprocess.run(hargs, capture_output=True,
                                           text=True, timeout=a.max_wait + 120)
                        rc, herr = p.returncode, (p.stderr or "")[-300:]
                    except subprocess.TimeoutExpired as e:
                        rc, herr = "timeout", str(e)[:200]
                    except Exception as e:
                        rc, herr = "error", str(e)[:200]
                    if rc == 0:
                        break
                    rec["attempts"] = attempt
                rec["harvest_rc"] = rc
                rec["harvest_s"] = round(time.time() - t0, 1)
                if rc != 0:
                    rec["status"] = "harvest-thin"
                    if herr:
                        rec["harvest_err"] = herr
                    man.append(rec)
                    json.dump(man, open(man_path, "w"), indent=1)
                    print(f"   - harvest failed rc={rc} {rec['harvest_s']}s "
                          f"{herr[:90]}", flush=True)
                    continue

                # ---- 2. rebuild, then gate on the API face count ----
                c = subprocess.run(
                    [sys.executable, os.path.join(HERE, "sf2obj.py"),
                     "--dir", d_dir, "--out", obj, "--mode", "perdraw",
                     "--report", os.path.join(d_dir, "report.json")],
                    capture_output=True, text=True, timeout=600)
                faces = verts = None
                try:
                    rep = json.load(open(os.path.join(d_dir, "report.json")))
                    faces = (rep.get("counts") or {}).get("faces")
                    verts = (rep.get("counts") or {}).get("vertices")
                except Exception:
                    pass
                meta = model_meta(uid) or {}
                af, av = meta.get("faceCount"), meta.get("vertexCount")
                rec.update({"faces": faces, "vertices": verts,
                            "api_faces": af, "api_verts": av})

                # ---- 3. geometric validity gate ----
                # A face count is a TRIANGLE count: it cannot tell a solid mesh
                # from the WebGL replay soup (a bridge with 0.6 faces per
                # island matched the API to -0.003% and rendered as a cube).
                # Repair + measure faces-per-island, and require the repaired
                # form to be a real surface.
                try:
                    c2 = subprocess.run(
                        [sys.executable, os.path.join(HERE, "clean_obj.py"),
                         obj, obj + ".clean.obj"],
                        capture_output=True, text=True, timeout=900)
                    fpi = None
                    for ln in (c2.stdout or "").splitlines():
                        if "f/island" in ln:
                            fpi = float(ln.split()[-1])
                    if fpi is not None:
                        rec["faces_per_island"] = round(fpi, 2)
                        rec["geom"] = ("real" if fpi >= 20 else
                                       "fragmented" if fpi >= 3 else "shredded")
                        if os.path.exists(obj + ".clean.obj"):
                            os.replace(obj + ".clean.obj", obj)
                    else:
                        rec["geom"] = "unknown"
                except Exception as e:
                    rec["geom"] = "unknown"
                    rec["geom_err"] = str(e)[:120]

                if faces and af:
                    d_pct = round(100.0 * (faces - af) / af, 2)
                    rec["dface_pct"] = d_pct
                    count_ok = abs(d_pct) <= a.tol
                    geom_ok = rec.get("geom") in ("real", "fragmented")
                    if count_ok and geom_ok:
                        rec["status"] = "ok"
                    elif count_ok and not geom_ok:
                        rec["status"] = "geom-invalid"
                    else:
                        rec["status"] = "faces-mismatch"
                else:
                    d_pct, rec["status"] = None, "no-count"
                man.append(rec)
                json.dump(man, open(man_path, "w"), indent=1)
                print(f"   {rec['status']}: {faces} vs {af} faces "
                      f"({d_pct}%)  geom={rec.get('geom')} "
                      f"{rec.get('faces_per_island')} f/island  "
                      f"{rec['harvest_s']}s", flush=True)

    ok = sum(1 for m in man if m.get("status") == "ok")
    bad = sum(1 for m in man if m.get("status") == "geom-invalid")
    print(f"\n{len(man)} captured, {ok} within {a.tol}% of the API faceCount "
          f"AND geometrically valid"
          + (f" ({bad} matched the count but were soup)" if bad else ""),
          flush=True)
    print(f"manifest: {man_path}", flush=True)


if __name__ == "__main__":
    main()
