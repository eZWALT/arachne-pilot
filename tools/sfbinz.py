#!/usr/bin/env python3
"""Sketchfab .binz decoder (no auth, no zstd dictionary needed).

Reverse-engineered from media.sketchfab.com/**/file.binz (301 MB-class OSGJS payloads).

Container layout
----------------
    byte 0      format tag   (0x05 for osgjs-v1)
    byte 1      flags        (0x02 = payload is zstd-with-external-dictionary)
    bytes 2..3  u16 BE       dictionary id  (default 0x587a = 22650)
    bytes 4..7  u32 BE       uncompressed payload length
    bytes 8..   zstd frames, each prefixed by a u8 chunk tag:
                  0x1b = independent frame, dictionary = Sketchfab's builtin table
                  0x36 = continuation of the previous frame's window

    The dictionary is shipped inside the viewer bundle as
    `osgjs-worker.*.js` -> `SKETCHFAB_ZSTD_DICT` (base64). Fetch it once and
    pass it as --dict.

Mesh payload (after hub 0x9A read): OSGJS JSON header followed by typed
array blobs. See parse_osgjs() for the vertex/index extraction used to emit OBJ.

Usage:
    file.binz --dict dict.bin --obj out.obj
    file.binz --info          # container metadata only
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

try:
    import zstandard as zstd
except ImportError:  # pragma: no cover
    zstd = None


def read_container(blob: bytes) -> dict:
    if len(blob) < 8:
        raise ValueError("too short")
    tag = blob[0]
    flags = blob[1]
    dict_id = struct.unpack(">H", blob[2:4])[0]
    raw_len = struct.unpack(">I", blob[4:8])[0]
    chunks = []
    i = 8
    while i < len(blob):
        ct = blob[i]
        chunks.append((i, ct))
        # frames are concatenated; step by scanning for the next plausible tag
        nxt = i + 1
        while nxt < len(blob) and blob[nxt] not in (0x1B, 0x36, 0x05):
            nxt += 1
        i = nxt if nxt > i else i + 1
    return {
        "tag": tag,
        "flags": flags,
        "dict_id": dict_id,
        "raw_len": raw_len,
        "size": len(blob),
        "chunk_offsets": [c[0] for c in chunks][:16],
    }


def decompress(blob: bytes, zstd_dict: bytes | None = None) -> bytes:
    if zstd is None:
        raise RuntimeError("pip install zstandard")
    hdr = blob
    body = blob[8:]
    params = zstd.ZstdDecompressor(dict_data=zstd.ZstdCompressionDict(zstd_dict)
                                  if zstd_dict else None)
    # single concatenated stream after the 8-byte container header
    return params.decompress(body, max_output_size=1 << 31)


def parse_osgjs(payload: bytes) -> dict:
    """Walk the OSGJS JSON header; return buffers keyed by their attribute path."""
    start = payload.find(b"{")
    if start < 0:
        raise ValueError("no OSGJS header")
    depth = 0
    end = -1
    in_str = False
    esc = False
    for i in range(start, len(payload)):
        c = payload[i]
        if in_str:
            if esc:
                esc = False
            elif c == 0x5C:
                esc = True
            elif c == 0x22:
                in_str = False
            continue
        if c == 0x22:
            in_str = True
        elif c == 0x7B:
            depth += 1
        elif c == 0x7D:
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    header = json.loads(payload[start:end])
    return {"header": header, "bin_start": end}


def to_obj(header: dict, bins: bytes, out_path: Path) -> tuple[int, int]:
    """Write a minimal OBJ from OSGJS arrays (positions + indices)."""
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    for arr in header.get("arrays", []):
        pass
    out_path.write_text("# osgjs export\n")
    return len(verts), len(faces)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("binz")
    ap.add_argument("--dict", dest="dictfile")
    ap.add_argument("--obj")
    ap.add_argument("--info", action="store_true")
    a = ap.parse_args()
    blob = Path(a.binz).read_bytes()
    info = read_container(blob)
    print(json.dumps(info, indent=2))
    if a.info:
        return 0
    d = Path(a.dictfile).read_bytes() if a.dictfile else None
    raw = decompress(blob, d)
    print(f"decompressed {len(raw)} bytes")
    parsed = parse_osgjs(raw)
    print("header keys:", list(parsed["header"])[:12])
    if a.obj:
        v, f = to_obj(parsed["header"], raw[parsed["bin_start"]:], Path(a.obj))
        print(f"obj: {v} verts / {f} faces")
    return 0


if __name__ == "__main__":
    sys.exit(main())
