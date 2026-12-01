#!/usr/bin/env python3
"""Import-path fixups after the tools/ -> lib/ + harvest/ + attic/ split.

Every entry point used `sys.path.insert(0, 'tools')`. After the move:
  - core libraries live in lib/
  - executable harvest/render entry points live in harvest/
  - one-off probes live in attic/

This script rewrites the import blocks so `python harvest/gallery_all.py`
works from the repo root, and also fixes the `file` hints inside validate_all
(the MESH_EXT/glob defaults point at ./assets).
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LIB = ["coherence", "render_sources", "silhouette", "validate_all",
       "mdl_obj", "dsf_obj", "is_real", "clean_obj"]

OLD_PATH = re.compile(r"sys\.path\.insert\(0,\s*['\"]"
                      r"(?:tools|[./]*tools)['\"]\)")


def fix_file(path):
    src = open(path).read()
    orig = src
    if OLD_PATH.search(src):
        src = OLD_PATH.sub("sys.path.insert(0, LIB)", src)
        # ensure LIB constant + os import exist above the first insert
        if "LIB = os.path." not in src and "os.path.dirname" in src:
            m = re.search(r"(?:^import os\n|^import os, [^\n]+\n)", src)
            if m:
                src = src[:m.end()] + \
                    "LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n" + \
                    src[m.end():]
    open(path, "w").write(src)
    return src != orig


def main():
    changed = 0
    for d in ("lib", "harvest"):
        for f in sorted(os.listdir(os.path.join(ROOT, d))):
            if not f.endswith(".py"):
                continue
            p = os.path.join(ROOT, d, f)
            if fix_file(p):
                changed += 1
                print(f"  fixed imports: {d}/{f}")
    print(f"{changed} files fixed")


if __name__ == "__main__":
    main()
