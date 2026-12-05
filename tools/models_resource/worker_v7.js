// ARACHNE-HACK: The Models Resource — full-site master worker v7.
// Key insight vs v6: every game-page asset card embeds its media gid via
// /media/asset_icons/<gid>/<aid>.png — same gid as /media/assets/<gid>/<aid>.zip.
// So: 1 game-page fetch -> full (aid -> gid) map -> direct zip downloads.
// No per-asset page visits at all. Concurrency 4. State in localStorage.__TMR7.
(() => {
  const LS = "__TMR7";
  const RELAY = "http://127.0.0.1:8978";
  const BASE = "https://models.spriters-resource.com";
  const GAMES_PAGES = 135;
  const PER_GAME_PAGE_CAP = 60;
  const CONC = 4;
  const ASSET_SLOW_MS = 150;
  const GAME_SLOW_MS = 300;

  const load = () => { try { return JSON.parse(localStorage.getItem(LS)) } catch { return null } };
  const save = (s) => { try { localStorage.setItem(LS, JSON.stringify(s)) } catch {} };
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));

  let S = load() || { games: [], gi: 0, done: {}, banked: 0, failed: 0, requeued: 0, t0: Date.now(), running: false };
  save(S);

  async function relayHas(rel) {
    try { const r = await fetch(`${RELAY}/head/${encodeURIComponent(encodeURIComponent(rel))}`, { method: "HEAD" }); return r.ok; } catch { return false; }
  }
  async function relayPut(rel, bytes) {
    try { const r = await fetch(`${RELAY}/put/${encodeURIComponent(encodeURIComponent(rel))}`, { method: "POST", body: bytes }); return r.ok; } catch { return false; }
  }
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
  async function fetchZip(url, rel) {
    try {
      if (await relayHas(rel)) return "exists";
      const r = await fetch(BASE + url);
      if (!r.ok) return null;
      const buf = await r.arrayBuffer();
      if (buf.byteLength < 1000) return null;
      if (!(await relayPut(rel, buf))) return null;
      return buf.byteLength;
    } catch { return null; }
  }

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
      await sleep(120);
    }
    S.games = [...all].map(s => { const [c, g] = s.split("/"); return { c, g } });
    save(S);
  }

  // Parse one game page: returns {pairs: Map aid->gid, assets: Set}
  function parseGamePage(t, c, g) {
    const gidMap = {};
    for (const m of t.matchAll(/\/media\/asset_icons\/(\d+)\/(\d+)\.png/g)) gidMap[m[2]] = m[1];
    const assets = new Set();
    const re = new RegExp(`/${c}/${g}/asset/(\\d+)/`, "g");
    for (const m of t.matchAll(re)) assets.add(m[1]);
    return { gidMap, assets };
  }

  async function harvestGame(c, g) {
    const key = `${c}/${g}`;
    // 1) collect all asset pages of this game
    const acc = { gidMap: {}, assets: new Set() };
    for (let p = 1; p <= PER_GAME_PAGE_CAP; p++) {
      const t = await getPage(`/${c}/${g}/` + (p > 1 ? `?p=${p}` : ""));
      if (!t) break;
      const before = acc.assets.size;
      const { gidMap, assets } = parseGamePage(t, c, g);
      Object.assign(acc.gidMap, gidMap);
      for (const a of assets) acc.assets.add(a);
      if (acc.assets.size === before && p > 1) break;
      await sleep(100);
    }
    // 2) download all zips concurrently
    const list = [...acc.assets];
    let ok = 0, i = 0;
    async function worker() {
      while (i < list.length) {
        const aid = list[i++];
        const gid = acc.gidMap[aid];
        let done = null;
        if (gid) done = await fetchZip(`/media/assets/${gid}/${aid}.zip`, `${c}/${g}/asset_${aid}.zip`);
        if (!done) {
          // rare fallback: asset page
          const at = await getPage(`/${c}/${g}/asset/${aid}/`);
          const zm = at && at.match(/href="(\/media\/assets\/\d+\/\d+\.zip[^"]*)"/);
          if (zm) done = await fetchZip(zm[1], `${c}/${g}/asset_${aid}.zip`);
        }
        if (done) { ok++; S.banked++; } else S.failed++;
        if ((i % 10) === 0) save(S);
        await sleep(ASSET_SLOW_MS);
      }
    }
    await Promise.all(Array.from({ length: CONC }, worker));
    S.done[key] = ok;
    save(S);
    return ok;
  }

  async function main() {
    if (S.running) return "already running";
    S.running = true; save(S);
    if (!S.games.length) await enumerateGames();
    while (S.gi < S.games.length) {
      const { c, g } = S.games[S.gi];
      if (S.done[`${c}/${g}`] !== undefined) { S.gi++; save(S); continue; }
      try { await harvestGame(c, g); } catch (e) {}
      S.gi++; save(S);
      await sleep(GAME_SLOW_MS);
    }
    S.running = false; save(S);
    return "done";
  }

  // one-time: import v6 state (games list + successes; failures requeued)
  function importV6() {
    try {
      const v6 = JSON.parse(localStorage.getItem("__TMR6"));
      if (v6 && v6.games && v6.games.length && !S.games.length) {
        S.games = v6.games; S.gi = v6.gi; S.banked = v6.banked || 0;
        // keep only games with >0 assets as done; failures get retried fresh
        S.done = {};
        for (const [k, v] of Object.entries(v6.done || {})) if (v > 0) S.done[k] = v;
        save(S);
        return `imported ${S.games.length} games, ${Object.keys(S.done).length} done kept`;
      }
      return "no v6 or already have games";
    } catch (e) { return "import err " + e.message; }
  }

  window.__TMR7 = {
    state: S, main, save, importV6,
    stats: () => ({ games: S.games.length, gi: S.gi, done: Object.keys(S.done).length, banked: S.banked, failed: S.failed }),
    requeueFailedGames: () => {
      let n = 0;
      for (const [k, v] of Object.entries(S.done)) if (v === 0) { delete S.done[k]; n++; }
      save(S); return `${n} games requeued`;
    },
  };
  return "worker v7 ready (call __TMR7.importV6() then __TMR7.main())";
})();
