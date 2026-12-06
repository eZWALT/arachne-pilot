#!/usr/bin/env python3
"""MEGA folder fetcher for ARACHNE-HACK (plain API + AES, no SDK).

Rebuilt from the session-proven /tmp/mega_list_working.py (PokéModels folder,
81/81 names decrypted) as a repo tool. Crypto scheme (VERIFIED end-to-end):

  - folder link: https://mega.nz/folder/<HANDLE>#<KEY>; KEY = b64url 16 bytes
  - API: POST https://g.api.mega.co.nz/cs?id=1&n=<HANDLE>
    [{'a':'f','c':1,'r':1}] -> node tree
  - node k field: 'sharehandle:wrapped32' (b64url). unwrap = AES-CBC
    (iv=0, master key) per 16-byte block -> 8 words
  - FILE node key: XOR-fold  fk = k[0:4] ^ k[4:8] (4 words = AES key);
    CTR nonce words = k[4:6]
  - attrs: AES-CBC iv=0 with fk -> b'MEGA{"n": "..."}'
  - download: [{'a':'g','p':<file handle>,'g':1}] -> {'g': url};
    payload = AES-CTR with fk, iv = k[4:6]||(0,0), incrementing low word

Usage:
  mega_fetch.py list  <folder_url>
  mega_fetch.py get   <folder_url> <outdir> [substring-filter]
  mega_fetch.py quota
"""
from __future__ import annotations

import base64
import json
import os
import struct
import sys
import urllib.request

from Crypto.Cipher import AES


def b64d(s: str) -> bytes:
    s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s)


def b64_to_a32(s: str) -> tuple:
    b = b64d(s)
    return struct.unpack(">%dI" % (len(b) // 4), b[: len(b) // 4 * 4])


def a32_to_str(a) -> bytes:
    return struct.pack(">%dI" % len(a), *a)


def str_to_a32(b: bytes) -> tuple:
    if len(b) % 4:
        b += b"\x00" * (4 - len(b) % 4)
    return struct.unpack(">%dI" % (len(b) // 4), b)


def unwrap_key(wrapped_b64: str, master: bytes) -> tuple:
    """AES-CBC (iv=0) per 16-byte block -> words."""
    a = b64_to_a32(wrapped_b64)
    out = ()
    for i in range(0, len(a), 4):
        blk = a32_to_str(a[i:i + 4])
        d = AES.new(master, AES.MODE_CBC, iv=b"\x00" * 16).decrypt(blk)
        out += str_to_a32(d)
    return out


def fold_file_key(k_words: tuple) -> tuple[bytes, bytes]:
    """XOR-fold k[0:4]^k[4:8] -> AES key; nonce = k[4:6]||(0,0)."""
    fk = tuple(k_words[i] ^ k_words[i + 4] for i in range(4))
    iv = k_words[4:6] + (0, 0)
    return a32_to_str(fk), a32_to_str(iv)


def decrypt_attrs(a_b64: str, fk: bytes) -> str | None:
    try:
        d = AES.new(fk, AES.MODE_CBC, iv=b"\x00" * 16).decrypt(b64d(a_b64))
    except Exception:
        return None
    txt = d.rstrip(b"\x00").decode("utf-8", "ignore")
    if txt[:6] == 'MEGA{"':
        try:
            return json.loads(txt[4:])["n"]
        except Exception:
            return None
    return None


def ctr_decrypt(key: bytes, iv16: bytes, data: bytes) -> bytes:
    """AES-CTR, 128-bit counter: iv || incrementing low word."""
    out = bytearray()
    iv = bytearray(iv16)
    for i in range(0, len(data), 16):
        ks = AES.new(key, AES.MODE_ECB).encrypt(bytes(iv))
        blk = data[i:i + 16]
        out += bytes(a ^ b for a, b in zip(blk, ks))
        w = struct.unpack(">4I", bytes(iv))
        iv = bytearray(a32_to_str((w[0], w[1], w[2], w[3] + 1)))
    return bytes(out)


class MegaFolder:
    def __init__(self, url: str):
        rest = url.split("/folder/", 1)[1] if "/folder/" in url else url
        handle, _, key = rest.partition("#")
        self.handle = handle
        self.master = a32_to_str(b64_to_a32(key))
        self.nodes = self._fetch_tree()

    def _api(self, payload: dict, sid: str = None):
        api = f"https://g.api.mega.co.nz/cs?id=1&n={self.handle}"
        if sid:
            api += f"&sid={sid}"
        req = urllib.request.Request(
            api, data=json.dumps([payload]).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())[0]

    def fetch_tree(self) -> list:
        return self._fetch_tree()

    def _fetch_tree(self) -> list:
        res = self._api({"a": "f", "c": 1, "r": 1})
        return res.get("f", [])

    @staticmethod
    def _wrapped_for(k_field: str, owner: str) -> str:
        """Extract the wrapped-key blob for OUR handle.

        Node k format variants seen in the wild:
          'handle:wrapped'                          (single)
          'otherhandle:w1/ourhandle:w2'            (multi-share: pick ours)
        """
        parts = k_field.split("/")
        for part in parts:
            h, _, w = part.partition(":")
            if h == owner:
                return w
        return parts[0].partition(":")[2]

    def files(self) -> list[dict]:
        by_id = {n["h"]: n for n in self.nodes}
        dirname: dict[str, str] = {}
        for n in self.nodes:
            if n.get("t") == 1:
                kw = unwrap_key(self._wrapped_for(n["k"], self.handle), self.master)
                if len(kw) < 8:
                    continue
                fk = a32_to_str(tuple(kw[i] ^ kw[i + 4] for i in range(4)))
                nm = decrypt_attrs(n.get("a", ""), fk) or n["h"]
                dirname[n["h"]] = nm
        out = []
        for n in self.nodes:
            if n.get("t") != 0:
                continue
            kw = unwrap_key(self._wrapped_for(n["k"], self.handle), self.master)
            if len(kw) < 8:
                continue
            fk, iv = fold_file_key(kw)
            name = decrypt_attrs(n.get("a", ""), fk) or n["h"]
            parts = []
            p = n.get("p")
            while p and p in dirname:
                parts.insert(0, dirname[p])
                p = by_id.get(p, {}).get("p")
            out.append({"id": n["h"], "size": n.get("s", 0), "name": name,
                        "dir": "/".join(parts), "fk": fk.hex(),
                        "iv": iv.hex()})
        return out

    def download(self, item: dict, out_root: str, sid: str = None) -> str:
        g = self._api({"a": "g", "p": item["id"], "g": 1}, sid=sid)
        if isinstance(g, int):
            raise IOError(f"MEGA API error {g} (over quota)" if g == -9
                          else f"MEGA API error {g}")
        url = g.get("g")
        if not url:
            raise IOError("no url (quota or gone)")
        out = os.path.join(out_root, item["dir"], item["name"])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        if os.path.exists(out) and os.path.getsize(out) == item["size"]:
            return out
        tmp = out + f".{os.getpid()}.part"
        n_read = 0
        with urllib.request.urlopen(url, timeout=600) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                n_read += len(chunk)
                f.write(chunk)
        if n_read != item["size"]:
            os.unlink(tmp)
            raise IOError(f"short read {n_read}/{item['size']}")
        with open(tmp, "rb") as f:
            blob = f.read()
        dec = ctr_decrypt(bytes.fromhex(item["fk"]),
                          bytes.fromhex(item["iv"]), blob)
        with open(out, "wb") as f:
            f.write(dec)
        os.unlink(tmp)
        return out


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "quota":
        api = "https://g.api.mega.co.nz/cs?id=1"
        req = urllib.request.Request(
            api, data=json.dumps([{"a": "uq", "xfer": 1, "strg": 1}]).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            print(json.dumps(json.loads(r.read()), indent=1))
        return
    folder = MegaFolder(sys.argv[2])
    items = folder.files()
    if cmd == "list":
        total = sum(i["size"] for i in items)
        for i in sorted(items, key=lambda x: x["name"]):
            print(f"{i['size']:>13,}  {i['dir']}/{i['name']}")
        print(f"\n{len(items)} files, {total:,} bytes")
        return
    if cmd == "get":
        outdir = sys.argv[3]
        pat = sys.argv[4] if len(sys.argv) > 4 else ""
        if pat:
            items = [i for i in items
                     if pat.lower() in i["name"].lower()
                     or pat.lower() in i["dir"].lower()]
        total = sum(i["size"] for i in items)
        print(f"{len(items)} files, {total:,} bytes -> {outdir}")
        done = fail = 0
        for i in items:
            try:
                folder.download(i, outdir)
                done += 1
                print(f"  + {i['dir']}/{i['name']} ({i['size']:,} B)")
            except Exception as e:
                fail += 1
                print(f"  ! {i['name']}: {e}")
                if "quota" in str(e).lower() or "over" in str(e).lower():
                    print("quota hit — retry later")
                    break
        print(f"done {done}/{len(items)} (failed {fail})")


if __name__ == "__main__":
    main()
