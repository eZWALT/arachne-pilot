#!/usr/bin/env python3
"""Renderosity: can we log in with an account whose row exists but is unconfirmed?

Meaning of the test:
  * register -> "/register/confirmation-email" means VALIDATION PASSED.
  * POST /password/email answering "We can't find a user" was read as
    "the row was never written", but that endpoint may only look at
    CONFIRMED users. So: register, then immediately attempt /login.
  * If login succeeds, the row exists and confirmation is only a gate we
    never actually needed.
"""
import re, sys, time, random, string
import requests

BASE = "https://www.renderosity.com"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def token(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % name, html) or \
        re.search(r'value="([^"]*)"[^>]*name="%s"' % name, html)
    return m.group(1) if m else ""


def run(tag):
    s = requests.Session()
    s.headers.update({"User-Agent": UA,
                      "Accept-Language": "en-US,en;q=0.9"})
    r = s.get(f"{BASE}/register", timeout=30)
    print(f"[{tag}] GET /register {r.status_code} {len(r.text)}B cookie={list(s.cookies.keys())}")
    data = {
        "_token": token(r.text, "_token"),
        "form_token": token(r.text, "form_token"),
        "redirect_url": "",
        "gclid": "",
        "name": "Walter Sperid",
        "username": "wsperid" + tag,
        "birthday": "1990-01-01",
        "email": f"unban420+rs{tag}@gmail.com",
        "password": "Str0ngPass!" + tag,
        "password_confirmation": "Str0ngPass!" + tag,
    }
    print(f"[{tag}] _token={data['_token'][:10]}... form_token={data['form_token'][:16]}...")
    p = s.post(f"{BASE}/register", data=data, timeout=45,
               headers={"Referer": f"{BASE}/register",
                        "Origin": BASE,
                        "Content-Type": "application/x-www-form-urlencoded"})
    print(f"[{tag}] POST /register {p.status_code} -> {p.url} ({len(p.text)}B)")

    # Did validation complain? Look for error text on the returned page.
    errs = re.findall(r'(?:class="[^"]*(?:error|invalid|danger)[^"]*"[^>]*>)([^<]{4,120})', p.text)
    for e in dict.fromkeys(errs):
        print(f"[{tag}]   field error: {e.strip()[:110]}")
    if "confirmation" in p.url:
        print(f"[{tag}]   -> redirected to confirmation page (validation PASSED)")

    # Now the actual experiment.
    l = s.get(f"{BASE}/login", timeout=30)
    ld = {"_token": token(l.text, "_token") or data["_token"],
          "form_token": token(l.text, "form_token"),
          "email": data["email"],
          "password": data["password"],
          "redirect_url": ""}
    lp = s.post(f"{BASE}/login", data=ld, timeout=45, allow_redirects=True,
                headers={"Referer": f"{BASE}/login", "Origin": BASE})
    print(f"[{tag}] POST /login {lp.status_code} -> {lp.url}")
    logged_in = ("/login" not in lp.url) or ("logout" in lp.text.lower())
    print(f"[{tag}] logged_in={logged_in}  has_logout={'logout' in lp.text.lower()}")
    if logged_in:
        tier = s.get(f"{BASE}/freestuff/items/100556/download", timeout=45,
                     allow_redirects=True)
        print(f"[{tag}] DOWNLOAD {tier.status_code} -> {tier.url} "
              f"{len(tier.content)}B ct={tier.headers.get('content-type')}")
        print(f"[{tag}] RESULT: {tier.status_code}")
    return data["email"], data["password"], logged_in


if __name__ == "__main__":
    tag = "".join(random.choice(string.ascii_lowercase) for _ in range(4))
    run(tag)
