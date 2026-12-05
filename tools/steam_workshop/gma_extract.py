#!/usr/bin/env python3
"""GMA (Garry's Mod Addon) parser/extractor for ARACHNE-HACK.

GMA format (after 'GMAD' magic):
  char     ident[4]      = 'GMAD'
  byte     version       (3)
  uint64   steamid
  uint64   timestamp
  string   content       (required content, e.g. 'Addon by ...')
  string   name
  string   description   (JSON blob)
  byte     addonAuthor
  uint32   addonVersion
  -- file table --
  while (uint32 fileNumber != 0):
      string fileName
      int64  fileSize
  uint32   fileCRC[...]   (legacy versions only)
  -- file payloads in order --

Files may be LZMA1-compressed as a whole (Workshop downloads). Detect by
first byte 0x5d and decompress with lzma.FORMAT_ALONE. Some SFM uploads
are ZIP containers instead (models + materials directly, no GMA inside) —
those are handled by extract() falling back to plain zip extraction.

Usage:
  gma_extract.py <file.gma> [--list] [--out DIR]
"""
from __future__ import annotations

import io
import lzma
import os
import struct
import sys
import zipfile

MAGIC = b"GMAD"


def read_cstr(f) -> str:
    out = bytearray()
    while True:
        c = f.read(1)
        if not c or c == b"\0":
            break
        out += c
    return out.decode("utf-8", "replace")


def load_gma(path_or_bytes):
    if isinstance(path_or_bytes, (bytes, bytearray)):
        raw = bytes(path_or_bytes)
    else:
        with open(path_or_bytes, "rb") as f:
            raw = f.read()
    # Workshop wraps some GMAs in LZMA1 (0x5d header). Some uploads carry a
    # few trailing bytes after the LZMA end-of-stream marker; one-shot
    # lzma.decompress() raises on those, so use the streaming decompressor
    # and ignore trailing data.
    if raw[:1] == b"\x5d":
        dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
        raw = dec.decompress(raw)
    if raw[:4] != MAGIC:
        raise ValueError(f"not a GMA (magic {raw[:4]!r})")
    f = io.BytesIO(raw)
    f.read(4)                      # magic
    version = struct.unpack("<B", f.read(1))[0]
    steamid = struct.unpack("<Q", f.read(8))[0]
    timestamp = struct.unpack("<Q", f.read(8))[0]  # v3: 8-byte timestamp
    content = read_cstr(f)
    name = read_cstr(f)
    desc = read_cstr(f)
    author = read_cstr(f)
    addon_ver = struct.unpack("<I", f.read(4))[0]
    files = []
    while True:
        num = struct.unpack("<I", f.read(4))[0]
        if num == 0:
            break
        fname = read_cstr(f)
        size = struct.unpack("<q", f.read(8))[0]
        crc = struct.unpack("<I", f.read(4))[0]
        files.append({"name": fname, "size": size, "crc": crc})
    data_start = f.tell()
    meta = {
        "version": version, "steamid": steamid, "timestamp": timestamp,
        "name": name, "desc": desc[:200], "addon_version": addon_ver,
        "files": files,
    }
    return meta, raw, data_start


def extract(path_or_bytes, out_dir: str, only_exts=None) -> list[str]:
    path = path_or_bytes if isinstance(path_or_bytes, str) else None
    # ZIP container (some SFM uploads post raw zips, not GMAs): the zip
    # members ARE the content (models/materials), so extract them directly.
    if path and zipfile.is_zipfile(path):
        written = []
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                if i.is_dir():
                    continue
                dest = os.path.join(out_dir, i.filename.replace("\\", "/"))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with z.open(i) as fsrc, open(dest, "wb") as fdst:
                    fdst.write(fsrc.read())
                written.append(dest)
        return written
    meta, raw, data_start = load_gma(path_or_bytes)
    f = io.BytesIO(raw)
    f.seek(data_start)
    written = []
    for entry in meta["files"]:
        blob = f.read(entry["size"])
        if only_exts and not entry["name"].lower().endswith(only_exts):
            continue
        dest = os.path.join(out_dir, entry["name"].replace("\\", "/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as out:
            out.write(blob)
        written.append(dest)
    return written


def sniff(path: str) -> str:
    """Classify a Workshop download: 'gma', 'zip', or 'other'."""
    if zipfile.is_zipfile(path):
        return "zip"
    with open(path, "rb") as f:
        head = f.read(5)
    if head[:1] == b"\x5d" or head[:4] == MAGIC:
        return "gma"
    return "other"


if __name__ == "__main__":
    gma = sys.argv[1]
    if "--list" in sys.argv:
        meta, _, _ = load_gma(gma)
        print(f"{meta['name']} (v{meta['version']}, {len(meta['files'])} files)")
        for e in meta["files"]:
            print(f"  {e['size']:>10,}  {e['name']}")
    else:
        out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "gma_out"
        n = extract(gma, out)
        print(f"extracted {len(n)} files -> {out}")
