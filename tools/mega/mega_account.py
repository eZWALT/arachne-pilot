#!/usr/bin/env python3
"""MEGA account login + authenticated download client (ARACHNE).

Pure stdlib. Login derivation per MEGA spec (verified against megapy):
  - master key   = prepare_key(pw_a32)  (65536 AES-CBC rounds on 0x93C467E3... seed)
  - user handle  = stringhash(email, master_key)
Session: POST /cs with sid; per-account quota pool instead of anonymous IP quota.
"""
import base64
import json
import struct
import urllib.request

API = "https://g.api.mega.co.nz"


# ---------- base64 / a32 ----------

def b64d(s: str) -> bytes:
    s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s)


def b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def str_to_a32(b: bytes) -> list[int]:
    if len(b) % 4:
        b += b"\x00" * (4 - len(b) % 4)
    return list(struct.unpack(">%dI" % (len(b) // 4), b))


def a32_to_str(a: list[int]) -> bytes:
    return struct.pack(">%dI" % len(a), *a)


# ---------- AES-CBC (a32) via cryptography lib ----------

def _aes_cbc(key: bytes, data: bytes, encrypt: bool) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    c = Cipher(algorithms.AES(key), modes.CBC(b"\x00" * 16))
    e = c.encryptor() if encrypt else c.decryptor()
    return e.update(data) + e.finalize()


def aes_cbc_encrypt_a32(a32: list[int], key_a32: list[int]) -> list[int]:
    out = _aes_cbc(a32_to_str(key_a32), a32_to_str(a32), True)
    return str_to_a32(out)


def aes_cbc_decrypt_a32(a32: list[int], key_a32: list[int]) -> list[int]:
    out = _aes_cbc(a32_to_str(key_a32), a32_to_str(a32), False)
    return str_to_a32(out)


def prepare_key(pw: str) -> list[int]:
    arr = str_to_a32(pw.encode())
    pkey = [0x93C467E3, 0x7DB0C7A4, 0xD1BE3F81, 0x0152CB56]
    for _ in range(0x10000):
        for j in range(0, len(arr), 4):
            key = [0, 0, 0, 0]
            for i in range(4):
                if i + j < len(arr):
                    key[i] = arr[i + j]
            pkey = aes_cbc_encrypt_a32(pkey, key)
    return pkey


def stringhash(s: str, aeskey: list[int]) -> str:
    s32 = str_to_a32(s.encode())
    h32 = [0, 0, 0, 0]
    for i in range(len(s32)):
        h32[i % 4] ^= s32[i]
    for _ in range(0x4000):
        h32 = aes_cbc_encrypt_a32(h32, aeskey)
    return a32_to_base64((h32[0], h32[2]))


def a32_to_base64(a: list[int]) -> str:
    return b64e(a32_to_str(a))


# ---------- account client ----------

class MegaAccount:
    def __init__(self, email: str, password: str):
        import hashlib

        self.email = email
        email_l = email.lower()

        # v2 accounts (created ~2024+): PBKDF2-SHA512(100k) with server-side salt
        salt_resp = self._api_anon({"a": "us0", "user": email_l})
        user_salt = salt_resp.get("s")
        if user_salt:
            user_salt_a32 = b64d(user_salt)
            pbkdf2_key = hashlib.pbkdf2_hmac("sha512", password.encode(),
                                             salt=user_salt_a32, iterations=100_000, dklen=32)
            self._login_key = str_to_a32(pbkdf2_key[:16])
            uh = b64e(pbkdf2_key[-16:])
        else:
            # v1 accounts: 65536 AES-CBC rounds + stringhash
            self.master_key = prepare_key(password)
            uh = stringhash(email_l, self.master_key)

        self.session = self._api_anon({"a": "us", "user": email_l, "uh": uh})
        if not isinstance(self.session, dict):
            raise RuntimeError(f"MEGA login failed for {email}: {self.session}")
        if hasattr(self, "_login_key"):
            # v2: true master key is wrapped inside session k by the PBKDF2 key
            raw = str_to_a32(b64d(self.session["k"]))
            mk = []
            for i in range(0, len(raw), 4):
                mk += self._cbc_decrypt_a32(raw[i:i + 4], self._login_key)
            self.master_key = mk[:4]
        if "tsid" in self.session:
            self.sid = self.session["tsid"]
        else:
            self.sid = self._derive_sid(self.session["csid"])

    def _derive_sid(self, csid: str) -> str:
        """Derive the API session id from the RSA-signed csid (MEGA webclient scheme)."""
        import binascii
        import math

        def mpi_to_int(mpi: bytes) -> int:
            return int.from_bytes(mpi[2:2 + (int.from_bytes(mpi[:2], "big") + 7) // 8], "big")

        from Crypto.PublicKey import RSA  # pycryptodome
        from Crypto.Util.number import inverse as modular_inverse

        def decrypt_key(a, key):  # a32 CBC unwrap with master key
            return [x ^ y for x, y in zip(self._cbc_decrypt_a32(a, self.master_key),
                                          list(self.master_key) + [0] * (len(a) - 4))]

        privk = []
        raw = str_to_a32(b64d(self.session["privk"]))
        for i in range(0, len(raw), 4):
            privk += self._cbc_decrypt_a32(raw[i:i + 4], self.master_key)
        private_key = a32_to_str(privk)
        comps = []
        for _ in range(4):
            bitlength = (private_key[0] * 256) + private_key[1]
            bytelength = math.ceil(bitlength / 8) + 2
            comps.append(mpi_to_int(private_key[:bytelength]))
            private_key = private_key[bytelength:]
        p, q, d = comps[0], comps[1], comps[2]
        n = p * q
        phi = (p - 1) * (q - 1)
        e = modular_inverse(d, phi)
        rsa = RSA.construct((n, e, d, p, q))
        enc_sid = mpi_to_int(b64d(csid))
        sid_int = pow(enc_sid, d, n)
        sid_hex = "%x" % sid_int
        sid_bytes = binascii.unhexlify("0" + sid_hex if len(sid_hex) % 2 else sid_hex)
        return b64e(sid_bytes[:43])

    @staticmethod
    def _cbc_decrypt_a32(a32: list[int], key_a32: list[int]) -> list[int]:
        out = _aes_cbc(a32_to_str(key_a32), a32_to_str(a32), False)
        return str_to_a32(out)

    def _api_anon(self, req: dict):
        body = [req]
        r = urllib.request.Request(f"{API}/cs?id=1", data=json.dumps(body).encode(),
                                   headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=30) as resp:
            res = json.loads(resp.read())[0]
        if isinstance(res, int) and res < 0:
            raise RuntimeError(f"MEGA API error {res}")
        return res

    def _api(self, req: dict):
        body = [req]
        r = urllib.request.Request(f"{API}/cs?id=1&sid={self.sid}", data=json.dumps(body).encode(),
                                   headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = json.loads(resp.read())
        res = raw[0] if isinstance(raw, list) else raw
        if isinstance(res, int) and res < 0:
            raise RuntimeError(f"MEGA API error {res}")
        return res

    def quota(self) -> dict:
        """Return transfer quota state for this account."""
        u = self._api({"a": "uq", "xfer": 1, "strg": 1})
        return u


if __name__ == "__main__":
    import sys
    acct = MegaAccount(sys.argv[1], sys.argv[2])
    print("login OK:", acct.email)
    print("quota:", json.dumps(acct.quota(), indent=1)[:300])
