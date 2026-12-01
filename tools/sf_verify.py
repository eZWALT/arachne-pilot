#!/usr/bin/env python3
"""Does sf_harvest + sf2obj reproduce Sketchfab's own vertex/face counts?

The acceptance test that matters is not "it produced an OBJ" but "the OBJ has
the same triangle count Sketchfab reports for the model". Anything less is silent
geometry loss, which is worse at scale than a smaller correct corpus.

Usage:
  python tools/sf_verify.py --n 8
"""
import argparse, json, os, shutil, subprocess, sys, urllib.request

API = "https://api.sketchfab.com/v3"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable


def api(path):
    req = urllib.request.Request(API + path, headers={"user-agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.loads(r.read())


def pick(n, lo=1500, hi=60000):
    """Downloadable, human-made models across a size range (not one author's style)."""
    out, page = [], 1
    while len(out) < n and page <= 6:
        d = api(f"/search?type=models&downloadable=true&count=24&page={page}"
                f"&min_face_count={lo}&max_face_count={hi}&sort_by=-likeCount")
        for r in d.get("results") or []:
            if r.get("faceCount") and r.get("vertexCount"):
                out.append(r)
        page += 1
    return out[:n]


def harvest(uid, tmp):
    sh = os.path.join(tmp, uid[:8])
    subprocess.run([PY, os.path.join(HERE, "sf_harvest.py"),
                    "--url", f"https://sketchfab.com/models/{uid}/embed"
                             "?autospin=0&ui_theme=dark",
                    "--out", sh, "--headless", "--max-wait", "50"],
                   cwd=ROOT, capture_output=True, timeout=180)
    return sh


def convert(sh, obj):
    # --mode perdraw is the mode that matches Sketchfab's own counts: `union`
    # folds the per-submesh draws together and collapses shared vertex pools
    # ("Matilda" read 471 faces under union vs 56,820 under perdraw, against an
    # API faceCount of 56,824). Gate every run on perdraw or the benchmark
    # lies to you about geometry loss.
    p = subprocess.run([PY, os.path.join(HERE, "sf2obj.py"),
                        "--dir", sh, "--out", obj, "--mode", "perdraw"],
                       cwd=ROOT, capture_output=True, timeout=180, text=True)
    try:
        return json.loads(p.stdout).get("counts", {})
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=8)
    tmp = os.environ.get("SFVERIFY_TMP","/tmp/sfverify")
    a = ap.parse_args()
    os.makedirs(tmp, exist_ok=True)
    rows = []
    for r in pick(a.n):
        uid = r["uid"]
        sh = harvest(uid, tmp)
        c = convert(sh, os.path.join(tmp, uid[:8] + ".obj"))
        v, f = c.get("vertices"), c.get("faces")
        av, af = r["vertexCount"], r["faceCount"]
        ok = (f == af)
        rows.append({"uid": uid, "name": r["name"][:26],
                     "api": (av, af), "got": (v, f),
                     "face_err_pct": None if not f else round(100 * (f - af) / af, 2),
                     "exact": ok})
        print(f"{'OK ' if ok else 'MISS'} {r['name'][:26]:28} "
              f"api {av:>7}/{af:>7}  got {v:>7}/{f:>7}  "
              f"dF={rows[-1]['face_err_pct']}%", flush=True)
    ex = sum(1 for x in rows if x["exact"])
    print(f"\nEXACT {ex}/{len(rows)}  "
          f"median |dF| = "
          f"{sorted(abs(x['face_err_pct'] or 0) for x in rows)[len(rows)//2]}%")
    json.dump(rows, open(os.path.join(tmp, "report.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
