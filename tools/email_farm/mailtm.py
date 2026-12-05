#!/usr/bin/env python3
"""mail.tm disposable mailbox client (ARACHNE email-code farming).

Pure REST: create mailbox -> JWT -> poll inbox -> extract codes.
No auth, no user dependency, works from any IP.

Usage as module:
    from mailtm import Mailbox
    mb = Mailbox.create()            # new random mailbox
    code = mb.wait_code(sender="secure.cgtrader.com", timeout=300)

CLI test:
    python3 mailtm.py
"""
import json
import random
import re
import string
import time
import urllib.request

API = "https://api.mail.tm"
PW = "Arachne#2026!Ludorum"


def _req(method, path, token=None, body=None):
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _domains():
    d = _req("GET", "/domains")
    return [x["domain"] for x in (d if isinstance(d, list) else d.get("hydra:member", []))]


class Mailbox:
    def __init__(self, address, token, account_id):
        self.address = address
        self.token = token
        self.account_id = account_id

    @classmethod
    def create(cls, domain=None):
        dom = domain or _domains()[0]
        local = "arachne" + "".join(random.choices(string.ascii_lowercase + string.digits, k=10))
        addr = f"{local}@{dom}"
        acct = _req("POST", "/accounts", body={"address": addr, "password": PW})
        tok = _req("POST", "/token", body={"address": addr, "password": PW})
        return cls(addr, tok["token"], acct["id"])

    def inbox(self):
        d = _req("GET", "/messages", token=self.token)
        msgs = d if isinstance(d, list) else d.get("hydra:member", [])
        return msgs

    def message(self, msg_id):
        return _req("GET", f"/messages/{msg_id}", token=self.token)

    def wait_code(self, sender_contains="", timeout=300, pattern=r"\b([0-9A-Z]{6,10})\b"):
        """Poll inbox until a message from sender arrives; return first code.

        Default pattern matches 6-10 char alphanumeric codes (RenderHub sends
        mixed like '124862A04'; CGTrader sends 6 digits — both match).
        The 'code is:' context is preferred when present.
        """
        t0 = time.time()
        seen = set()
        ctx_re = re.compile(r"(?:code|Code|CODE|verification|otp)[^0-9A-Z]{0,40}([0-9A-Z]{6,10})\b")
        while time.time() - t0 < timeout:
            for m in self.inbox():
                if m["id"] in seen:
                    continue
                frm = (m.get("from") or {}).get("address", "") or ""
                if sender_contains and sender_contains not in frm:
                    seen.add(m["id"])
                    continue
                full = self.message(m["id"])
                html = full.get("html")
                if isinstance(html, list):
                    html = " ".join(str(x) for x in html)
                blob = f"{m.get('subject','')} {full.get('text') or ''} {html or ''}"
                mctx = ctx_re.search(blob)
                if mctx:
                    return mctx.group(1)
                match = re.search(pattern, blob)
                if match:
                    return match.group(1)
                seen.add(m["id"])
            time.sleep(6)
        return None

    def wait_link(self, sender_contains="", timeout=300, host_hint=""):
        """Poll inbox until a message arrives; return first http(s) link."""
        t0 = time.time()
        seen = set()
        while time.time() - t0 < timeout:
            for m in self.inbox():
                if m["id"] in seen:
                    continue
                frm = (m.get("from") or {}).get("address", "") or ""
                if sender_contains and sender_contains not in frm:
                    seen.add(m["id"])
                    continue
                full = self.message(m["id"])
                blob = json.dumps(full)
                links = re.findall(r'https?://[^\s"\'<>]+', blob)
                if links:
                    if host_hint:
                        hits = [l for l in links if host_hint in l]
                        if hits:
                            return hits[0]
                    else:
                        return links[0]
                seen.add(m["id"])
            time.sleep(6)
        return None


if __name__ == "__main__":
    mb = Mailbox.create()
    print("mailbox:", mb.address)
    print("inbox:", len(mb.inbox()), "messages")
