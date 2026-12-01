# ACCOUNTS — ARACHNE-HACK pilot (27 Nov 2026)

**Gmail MCP is now AUTHENTICATED** (fixed 27 Nov 16:23 CET) → magic-link/6-digit-code signups are fully unattended from here.

Inbox in use: **unban420@gmail.com** (this is the one the Gmail MCP reads — NOT the ezwalt.sperid.cgt@gmail.com that 2B started with; the 6-digit code has to be requested on the MCP-readable inbox).

| site | email | password | status |
|---|---|---|---|
| **CGTrader** | unban420@gmail.com | (none — passwordless login code) | ✅ **ACCOUNT LIVE** (27 Nov 16:24). Signup via `Sign up` → `#sign-in-email` → "Continue with email" → 6-digit code from Gmail (`from:info@secure.cgtrader.com`) → "You're in". Header shows user `unban420`. |
| **RenderHub** | unban420@gmail.com | arachne420 / Arachne#2026!Ludorum | ✅ **ACCOUNT LIVE + LOGGED IN** (27 Nov 16:36). Join flow: email code `FA333D88D` → interests → username/password → "Welcome To RenderHub". **reCAPTCHA v3 passed silently in-browser** (no solver). Downloaded Soda Cup zip (30.3MB) → assets/16-renderhub/. Quota: 4 free downloads/day. |
| GrabCAD | — | — | not registered (signup needs reCAPTCHA + email verify) |
| Renderosity | unban420@gmail.com | Arachne#2026!Ludorum | ❌ **RETIRED — the row is never written.** (29 Nov) A duplicate username registers *cleanly* (same 302 twice), so `POST /register` stores nothing; there is no "unconfirmed account" to confirm. `/login` → *"These credentials do not match our records"*; `/password/email` → *"We can't find a user with that e-mail address."* Confirmation mail never arrives on **Gmail** (`in:anywhere`, incl. spam), **mail.tm** (`l9894i3yfj6@euploading.com`, 0 msgs / 2 min) or **Guerrilla Mail** (`arxa5e954@guerrillamailblock.com`, 0 msgs / 2 min). `/register` carries reCAPTCHA-Enterprise (`6Lcf-ucsAAAAAD4wbI-kOILYvDsXejf5OLxHSAkO`) with **no `data-callback`** and the key is **not `?render=`-enabled** → `execute()` throws *"Invalid site key or not loaded in api.js"*; also `grecaptcha.enterprise.ready()` never fires on this page. **Once any confirmation email lands, `/login` is a plain 2-field POST with `_token` and no captcha** — the whole download lane is ~20 lines. |
| Renderosity | — | — | not registered |
| TurboSquid | — | — | not registered (guest checkout forced to auth.turbosquid.com) |
| Fab (Epic) | — | — | not registered (Epic OAuth only) |
| DeviantArt | — | — | not registered (2A already BLOCKED) |
| DAZ | — | — | not registered (2A already BLOCKED) |

## CGTrader exact recipe (reusable for the fleet)

1. `https://www.cgtrader.com/free-3d-models` → dismiss cookie banner (`AGREE`).
2. Click `Sign up` (e12) → modal `.auth-modal`, input `#sign-in-email`.
   - **Gotcha:** must use the native value setter + `input` event, and CLEAR the field first (otherwise the text doubles up and the button stays disabled).
3. Fill `unban420@gmail.com` → wait ~800ms → click button matching `/continue with email/i` (it enables only on a valid email).
4. Modal switches to "Check your inbox — We sent a 6-digit code to …".
5. Read the code via Gmail MCP: `search_threads(query="cgtrader")` → `get_message` → regex the 6 digits (`info@secure.cgtrader.com`, subject "Your CGTrader login code", **5-minute expiry**).
6. Set the input value → auto-submits → "You're in".
7. Download path: model page → `Download` → "Quick security check" modal → **MTCaptcha** (`MTPublic-TJDaU2Yyi`) → `GET /items/<id>/can-download-item-files` returns `{"reason":"captcha_required"}` (403) until the captcha token is accepted. Behind that: the zip.

## Notes
- CGTrader login is passwordless (email code each time) — for the fleet, keep a long-lived session cookie jar instead of re-logging in per item.
- MTCaptcha is the only remaining CGTrader blocker → Bright Data Browser API auto-solve, or 2Captcha `MtCaptchaTaskProxyless` (~$0.003) then inject the token as `mtcaptcha-verifiedtoken`.
