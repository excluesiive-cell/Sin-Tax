// Added for Sin Tax. Once a minute, asks the Sin Tax app on this PC whether a check is due; if so, reads your
// sales history from the trade site and hands it over. It also waits for item searches from Sin Tax and runs them, like
// typing them into the trade site yourself. It only reads: it never buys, whispers or travels, never reads cookies, and
// talks to nobody else.
const APP = 'http://127.0.0.1:47813';
const SITE = 'https://www.pathofexile.com';
const tell = d => fetch(APP + '/sales', { method: 'POST', headers: { 'X-Sin-Tax': '1' }, body: JSON.stringify(d) });
const slim = list => (Array.isArray(list) ? list : []).map(s => ({
  item_id: s?.item_id, time: s?.time, price: s?.price,
  item: { name: s?.item?.name, typeLine: s?.item?.typeLine, stackSize: s?.item?.stackSize },
}));

async function check() {
  let next;
  try { next = await (await fetch(APP + '/next', { headers: { 'X-Sin-Tax': '1' } })).json(); } catch { return; } // Sin Tax is closed
  if (!next.go || !next.league) return;
  const d = { checked: true, league: next.league, status: 0, retry: 0, state: '', sales: [] };
  try {
    const r = await fetch(`${SITE}/api/trade2/history/poe2/${encodeURIComponent(next.league)}`, { credentials: 'include' });
    d.status = r.status;
    d.retry = Number(r.headers.get('Retry-After')) || 0;
    d.state = r.headers.get('X-Rate-Limit-Account-State') || '';
    if (r.ok) d.sales = slim((await r.json()).result);
  } catch { if (d.status === 200) d.status = 0; }
  try { await tell(d); } catch { /* closed meanwhile */ }
}

const limits = r => (r.headers.get('X-Rate-Limit-Rules') || '').split(',').map(n => n.trim()).filter(Boolean)
  .map(n => [r.headers.get('X-Rate-Limit-' + n) || '', r.headers.get(`X-Rate-Limit-${n}-State`) || '']);

// What an item for sale says on it, for the deal finder: kind, numbers, requirements and mods with their tiers.
const plain = s => String(s ?? '').replace(/\[(?:[^\]|]*\|)?([^\]]*)\]/g, '$1').slice(0, 300);
const SORTS = [['implicit', 'implicitMods'], ['enchant', 'enchantMods'], ['rune', 'runeMods'], ['fractured', 'fracturedMods'], ['desecrated', 'desecratedMods'], ['crafted', 'craftedMods'], ['explicit', 'explicitMods']];
const brief = i => ({
  n: i.name, t: i.typeLine, b: i.baseType, r: i.rarity, l: i.ilvl, c: i.corrupted ? 1 : 0, x: i.mirrored || i.duplicated ? 1 : 0, u: i.identified === false ? 1 : 0, s: (i.sockets || []).length,
  p: (i.properties || []).map(p => [plain(p.name), (p.values || []).map(v => v[0]).join(', '), p.values?.[0]?.[1] || 0]),
  q: (i.requirements || []).map(p => [plain(p.name), p.values?.[0]?.[0]]),
  m: SORTS.flatMap(([kind, list]) => (i[list] || []).map(e => {
    const parts = e?.mods || [], one = parts[0] || {};
    return [kind, plain(typeof e === 'string' ? e : e.description), one.tier || '', one.name || '', one.level || 0, parts.length === 1 ? (one.magnitudes || []).map(g => [Number(g.min), Number(g.max)]) : []];
  })),
});

// One search: the first ten listings (up to fifty for the deal finder), slimmed down to price, age, name and base.
async function look(job) {
  const d = { id: job.id, status: 0, retry: 0, limits: [], total: 0, rows: [], query: '' };
  const go = async (path, opt) => {
    const r = await fetch(SITE + path, { credentials: 'include', ...opt });
    d.status = r.status; d.retry = Number(r.headers.get('Retry-After')) || 0; d.limits.push(...limits(r));
    return r.ok ? r.json() : null;
  };
  try {
    const s = await go(`/api/trade2/search/poe2/${encodeURIComponent(job.league)}`,
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(job.body) });
    if (s?.id) { d.total = s.total || 0; d.query = s.id; }
    if (s?.result?.length) {
      const take = Math.min(50, Math.max(10, Number(job.take) || 10), s.result.length);
      for (let i = 0; i < take; i += 10) {
        const f = await go(`/api/trade2/fetch/${s.result.slice(i, i + 10).join(',')}?query=${encodeURIComponent(s.id)}&realm=poe2`);
        if (!f) { if (i) d.status = 200; break; } // keep what was read; the limits above say when to go on
        d.rows.push(...(f.result || []).filter(x => x?.listing?.price).map(x => ({
          amount: x.listing.price.amount, cur: x.listing.price.currency, at: x.listing.indexed, name: x.item?.name, base: x.item?.baseType, ...(job.full && x.item ? { item: brief(x.item) } : {}) })));
      }
    }
  } catch { d.status = 0; }
  await fetch(APP + '/found', { method: 'POST', headers: { 'X-Sin-Tax': '1' }, body: JSON.stringify(d) });
}

// Are you signed in? Only yes or no is passed on: the account page answers 200 or 401, and nothing on it is read.
async function who() {
  let signed = null;
  try {
    const r = await fetch(SITE + '/my-account', { credentials: 'include', cache: 'no-store' });
    signed = r.status === 200 && !r.url.includes('/login') ? true : r.status === 401 || r.url.includes('/login') ? false : null;
    r.body?.cancel();
  } catch { /* offline */ }
  await fetch(APP + '/who', { method: 'POST', headers: { 'X-Sin-Tax': '1' }, body: JSON.stringify({ signed }) });
}

// When Sin Tax was updated, the files in this add-on's folder are newer than what Chrome is running: load them.
async function renew() {
  try {
    const disk = await (await fetch(chrome.runtime.getURL('manifest.json'), { cache: 'no-store' })).json();
    if (disk.version && disk.version !== chrome.runtime.getManifest().version) chrome.runtime.reload();
  } catch { /* half-copied files: next time */ }
}

// Waits on Sin Tax for the next search. Stops when Sin Tax is closed; the alarm below starts it again.
let listening = false;
async function listen() {
  if (listening) return;
  listening = true;
  try {
    for (;;) {
      const r = await fetch(APP + '/ask', { headers: { 'X-Sin-Tax': '1' } });
      if (!r.ok) break;
      const { job, who: ask } = await r.json();
      if (ask) await who();
      if (job) await look(job);
      await chrome.runtime.getPlatformInfo(); // tells Chrome this is still in use
    }
  } catch { /* Sin Tax is closed */ }
  listening = false;
}

const start = () => { chrome.alarms.create('sintax', { periodInMinutes: 1, delayInMinutes: 0.5 }); chrome.alarms.create('listen', { periodInMinutes: 0.5 }); check(); listen(); };
chrome.runtime.onInstalled.addListener(start);
chrome.runtime.onStartup.addListener(start);
chrome.alarms.onAlarm.addListener(async a => { if (a.name === 'sintax') { await renew(); check(); } listen(); });
// Sales the History tab already has (for example after you press its refresh button)
chrome.runtime.onMessage.addListener(m => { if (m?.sintax) tell({ league: m.league, sales: slim(m.sales) }).catch(() => {}); });
