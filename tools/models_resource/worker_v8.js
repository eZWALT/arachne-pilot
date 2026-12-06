// ARACHNE-HACK: The Models Resource — self-healing worker v8.
// v7 + auto-recovery: consecutive-403 counter triggers location.reload()
// (CF turnstile auto-passes, localStorage survives, boot flag auto-resumes).
// State in localStorage.__TMR8 (imports v7 state if present).
(() => {
  const LS = "__TMR8";
  const RELAY = "http://127.0.0.1:8978";
  const BASE = "https://models.spriters-resource.com";
  const PER_GAME_PAGE_CAP = 60;
  const CONC = 4;
  const ASSET_SLOW_MS = 150;
  const GAME_SLOW_MS = 300;
  const RELOAD_403_THRESHOLD = 15;

  const load = () => { try { return JSON.parse(localStorage.getItem(LS)) } catch { return null } };
  const save = (s) => { try { localStorage.setItem(LS, JSON.stringify(s)) } catch {} };
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));

  // migrate v7 state if v8 state absent
  let S = load();
  if (!S) {
    try {
      const v7 = JSON.parse(localStorage.getItem("__TMR7"));
      S = v7 || { games: [], gi: 0, done: {}, banked: 0, failed: 0, t0: Date.now(), running: false };
    } catch { S = { games: [], gi: 0, done: {}, banked: 0, failed: 0, t0: Date.now(), running: false }; }
  }
  S.running = false;
  S.consec403 = 0;
  save(S);

  async function relayHas(rel) {
    try { const r = await fetch(`${RELAY}/head/${encodeURIComponent(encodeURIComponent(rel))}`, { method: "HEAD" }); return r.ok; } catch { return false; }
  }
  async function relayPut(rel, bytes) {
    try { const r = await fetch(`${RELAY}/put/${encodeURIComponent(encodeURIComponent(rel))}`, { method: "POST", body: bytes }); return r.ok; } catch { return false; }
  }
  async function getPage(path) {
    for (let i = 0; i < 4; i++) {
      try {
        const r = await fetch(BASE + path);
        if (r.status === 403) {
          S.consec403++;
          if (S.consec403 > RELOAD_403_THRESHOLD) {
            console.log("[v8] 403 threshold hit — self-healing reload");
            S.running = false;
            localStorage.setItem("__TMR_BOOT", "1");
            save(S);
            location.reload();
            return null;
          }
          await sleep(6000);
          continue;
        }
        S.consec403 = 0;
        if (r.ok) return await r.text();
        return null;
      } catch { await sleep(3000); }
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
    const list = [...acc.assets];
    let ok = 0, i = 0;
    async function worker() {
      while (i < list.length) {
        const aid = list[i++];
        const gid = acc.gidMap[aid];
        let done = null;
        if (gid) done = await fetchZip(`/media/assets/${gid}/${aid}.zip`, `${c}/${g}/asset_${aid}.zip`);
        if (!done) {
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
    while (S.gi < S.games.length) {
      const { c, g } = S.games[S.gi];
      if (S.done[`${c}/${g}`] !== undefined) { S.gi++; save(S); continue; }
      try { await harvestGame(c, g); } catch (e) {}
      S.gi++; save(S);
      await sleep(GAME_SLOW_MS);
    }
    S.running = false; save(S);
    localStorage.removeItem("__TMR_BOOT");
    return "done";
  }
  window.__TMR8 = {
    state: S, main, save,
    stats: () => ({ games: S.games.length, gi: S.gi, done: Object.keys(S.done).length, banked: S.banked, failed: S.failed, consec403: S.consec403 }),
    requeueFailedGames: () => {
      let n = 0;
      for (const [k, v] of Object.entries(S.done)) if (v === 0) { delete S.done[k]; n++; }
      save(S); return `${n} games requeued`;
    },
  };
  // watchdog: re-launch if loop dies (but NOT if we self-heal-reloaded recently)
  if (window.__TMR_WATCHDOG) clearInterval(window.__TMR_WATCHDOG);
  window.__TMR_WATCHDOG = setInterval(async () => {
    try {
      const St = window.__TMR8.state;
      if (St && !St.running && St.gi < St.games.length) {
        window.__TMR8.main().catch(() => {});
      }
    } catch (e) {}
  }, 300000);
  // boot flag: if we just self-healed via reload, auto-resume
  if (localStorage.getItem("__TMR_BOOT") === "1") {
    window.__TMR8.requeueFailedGames();
    window.__TMR8.main().then(x => console.log("[v8] self-healed resume:", x)).catch(e => console.log("[v8] resume err", e.message));
    return "v8 ready + self-healed resume";
  }
  return "worker v8 ready";
})();
