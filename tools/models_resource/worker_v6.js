// ARACHNE-HACK: The Models Resource — full-site master worker v6.
// Runs in the blessed CF-passed tab on models.spriters-resource.com.
// State survives navigation via localStorage.__TMR6.
// Download path: game page -> asset pages -> /media/assets/<gid>/<aid>.zip
// via fetch() (same-origin, CF cookies) -> POST to local relay :8978 -> S3.
//
// Deploy: paste whole file into console, or CDP Runtime.evaluate.

(() => {
  const LS = "__TMR6";
  const RELAY = "http://127.0.0.1:8978";
  const BASE = "https://models.spriters-resource.com";
  const GAMES_PAGES = 135;         // 4966 games @ ~51/page (verified full enumeration)
  const PER_GAME_PAGE_CAP = 60;    // game ?p=N pagination cap per game
  const ASSET_SLOW_MS = 250;       // politeness between zip fetches
  const GAME_SLOW_MS = 400;

  const load = () => { try { return JSON.parse(localStorage.getItem(LS)) } catch { return null } };
  const save = (s) => localStorage.setItem(LS, JSON.stringify(s));
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));

  let S = load() || {
    games: [],            // [{c:"console_slug", g:"game_slug"}]
    gi: 0,                // index into games
    done: {},             // "console/game" -> nAssets (finished games)
    banked: 0, failed: 0, t0: Date.now(),
    running: false,
  };
  save(S);

  // ---- relay helpers ----------------------------------------------------
  async function relayHas(rel) {
    try {
      const r = await fetch(`${RELAY}/head/${encodeURIComponent(encodeURIComponent(rel))}`, { method: "HEAD" });
      return r.ok;
    } catch { return false; }
  }
  async function relayPut(rel, bytes) {
    try {
      const r = await fetch(`${RELAY}/put/${encodeURIComponent(encodeURIComponent(rel))}`, {
        method: "POST", body: bytes,
      });
      return r.ok;
    } catch { return false; }
  }

  // ---- fetch helpers ----------------------------------------------------
  async function getPage(path) {
    for (let i = 0; i < 3; i++) {
      try {
        const r = await fetch(BASE + path);
        if (r.status === 403) { await sleep(4000); continue; }
        if (r.ok) return await r.text();
        return null;
      } catch { await sleep(2000); }
    }
    return null;
  }

  async function fetchZip(path, rel) {
    try {
      if (await relayHas(rel)) return "exists";
      const r = await fetch(BASE + path);
      if (!r.ok) return null;
      const buf = await r.arrayBuffer();
      if (buf.byteLength < 1000) return null;         // CF/error page
      if (!(await relayPut(rel, buf))) return null;
      return buf.byteLength;
    } catch { return null; }
  }

  // ---- phases -----------------------------------------------------------
  async function enumerateGames() {
    const all = new Set();
    for (let p = 1; p <= GAMES_PAGES; p++) {
      const t = await getPage(`/browse/games/?p=${p}`);
      if (!t) continue;
      for (const m of t.matchAll(/href="\/([a-z_0-9]+)\/([a-z_0-9]+)\/(?:"|\?)/g)) {
        if (m[1] === "page" || m[1] === "process" || m[1] === "browse") continue;
        all.add(`${m[1]}/${m[2]}`);
      }
      if (p % 20 === 0) { S.games = [...all].map(s => { const [c, g] = s.split("/"); return { c, g } }); save(S); }
      await sleep(150);
    }
    S.games = [...all].map(s => { const [c, g] = s.split("/"); return { c, g } });
    S.totalGames = S.games.length;
    save(S);
  }

  async function harvestGame(c, g) {
    const key = `${c}/${g}`;
    let assets = new Set();
    for (let p = 1; p <= PER_GAME_PAGE_CAP; p++) {
      const t = await getPage(`/${c}/${g}/` + (p > 1 ? `?p=${p}` : ""));
      if (!t) break;
      const before = assets.size;
      for (const m of t.matchAll(new RegExp(`/${c}/${g}/asset/(\\d+)/`, "g"))) assets.add(m[1]);
      if (assets.size === before && p > 1) break;
      await sleep(120);
    }
    // Learn the game's media group id (gid) from ONE asset page, then fetch all
    // zips directly from /media/assets/<gid>/<aid>.zip (no per-asset pages).
    let gid = null;
    for (const aid of assets) {
      const at = await getPage(`/${c}/${g}/asset/${aid}/`);
      const zm = at && at.match(/href="(\/media\/assets\/(\d+)\/\d+\.zip[^"]*)"/);
      if (zm) { gid = zm[2]; break; }
    }
    let ok = 0, pageFallbacks = 0;
    for (const aid of assets) {
      const rel = `${c}/${g}/asset_${aid}.zip`;
      let done = null;
      if (gid) done = await fetchZip(`/media/assets/${gid}/${aid}.zip`, rel);
      if (!done) {                       // fallback: per-asset page
        const at = await getPage(`/${c}/${g}/asset/${aid}/`);
        const zm = at && at.match(/href="(\/media\/assets\/\d+\/\d+\.zip[^"]*)"/);
        if (zm) { done = await fetchZip(zm[1], rel); pageFallbacks++; }
      }
      if (done) { ok++; S.banked++; } else S.failed++;
      save(S);
      await sleep(ASSET_SLOW_MS);
    }
    S.done[key] = ok;
    return ok;
  }

  async function main() {
    if (S.running) return "already running";
    S.running = true; save(S);
    if (!S.games.length) await enumerateGames();
    console.log(`[TMR6] ${S.games.length} games, resuming at ${S.gi}`);
    while (S.gi < S.games.length) {
      const { c, g } = S.games[S.gi];
      if (S.done[`${c}/${g}`] !== undefined) { S.gi++; save(S); continue; }
      try {
        const n = await harvestGame(c, g);
        console.log(`[TMR6] ${c}/${g}: ${n} assets (total ${S.banked})`);
      } catch (e) { console.warn(`[TMR6] ${c}/${g} error`, e); }
      S.gi++; save(S);
      await sleep(GAME_SLOW_MS);
    }
    S.running = false; save(S);
    console.log(`[TMR6] COMPLETE: ${S.banked} banked, ${S.failed} failed`);
    return "done";
  }

  window.__TMR6 = { state: S, main, save };
  main().then(r => console.log("[TMR6] main ->", r));
})();
