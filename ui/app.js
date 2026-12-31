/* The page. The engine sends its whole state (S); every view is drawn from it and only what differs is touched. */
const APP_VERSION = '__VERSION__', MINI = new URLSearchParams(location.search).get('mini');
const $ = (q, r = document) => r.querySelector(q);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const cls = (o) => Object.keys(o).filter(k => o[k]).join(' ');
const LOOKS = { hood: ['The Hooded One', '#a78bfa'], mirror: ['Delirium Mirror', '#6fdcd6'], rebirth: ['Archon of Rebirth', '#b9cf78'], ash: ['Archon of Ash', '#ff9466'], destruction: ['Archon of Destruction', '#ffcb5c'],
  divinity: ['Archon of Divinity', '#ecd9a0'], corruption: ['Archon of Corruption', '#ff6b7a'], arbiter: ['Arbiter of Divinity', '#8fb7ff'], blood: ['Eternal Bloodreaver', '#ff8fa8'] };
const P = {
  items: 'M4 7.5 12 3.5l8 4v9l-8 4-8-4zM4 7.5l8 4 8-4M12 11.5v9', market: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM20 20l-4-4', exchange: 'M4 8h14M14.5 4.5 18 8l-3.5 3.5M20 16H6M9.5 12.5 6 16l3.5 3.5',
  deals: 'M12.5 4H20v7.5L11.5 20 4 12.500zM16 8v.01', sales: 'M4 19V9M10 19V5M16 19v-7M21 19H3', settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM19 12a7 7 0 0 0-.1-1.300l2-1.500-2-3.400-2.300 1a7 7 0 0 0-2.300-1.300L14 3h-4l-.3 2.500a7 7 0 0 0-2.300 1.300l-2.300-1-2 3.400 2 1.500a7 7 0 0 0 0 2.600l-2 1.500 2 3.400 2.300-1a7 7 0 0 0 2.300 1.300L10 21h4l.3-2.500a7 7 0 0 0 2.300-1.300l2.300 1 2-3.400-2-1.500c.1-.4.1-.9.1-1.300Z',
  x: 'M6 6l12 12M18 6 6 18', up: 'M12 19V5M6 11l6-6 6 6', down: 'M12 5v14M6 13l6 6 6-6', same: 'M6 9h12M6 15h12', craft: 'm14 6 4 4M4 20l9.500-9.500M12.500 4.500l7 7 1.500-4-4.500-4.500z', no: 'M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16ZM6.500 6.500l11 11',
  bell: 'M6 16V11a6 6 0 1 1 12 0v5l1.500 2h-15zM10 20.500h4', heart: 'M12 20 4.600 12.700a4.700 4.700 0 0 1 6.700-6.600l.7.7.7-.7a4.700 4.700 0 0 1 6.700 6.600z', chat: 'M4 5h16v11h-9l-5 4v-4H4z', photo: 'M4 6h16v13H4zM4 16l4.500-4.500 4 4 2.500-2.500 5 5M15.500 10v.01', people: 'M9 11a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7ZM2.500 20a6.500 6.500 0 0 1 13 0M16 4.500a3.500 3.500 0 0 1 0 6.500M18 14a6.500 6.500 0 0 1 3.500 6',
  builds: 'M12 3.500 19 6v6c0 4.500-3 7-7 8.500C8 19 5 16.500 5 12V6zM9 12l2 2 4-4', hideout: 'M4 20V11l8-7 8 7v9M9.500 20v-5a2.500 2.500 0 0 1 5 0v5M3 20h18',
  star: 'M12 4l2.500 5.200 5.700.7-4.200 3.900 1.100 5.600L12 16.600l-5.100 2.800L8 13.800 3.800 9.900l5.700-.7z', warn: 'M12 9v4.500M12 17v.01M12 4 3 19.500h18z', plus: 'M12 5v14M5 12h14', ok: 'm5 12.500 4.500 4.500L19 7.500', out: 'M14 5h5v5M19 5l-8 8M18 14v5H5V6h5', main: 'M4 5h16v11H4zM9 20h6' };
const I = (n, c = 'i') => `<svg class="${c}" viewBox="0 0 24 24" aria-hidden="true"><path d="${P[n]}"/></svg>`;
const HOOD = c => `<svg class="${c}" viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" fill="#1a1426"/><path d="M32 7C44 13 52 27 54 57H10C12 27 20 13 32 7Z" fill="#7d5bd0"/><path d="M32 19c9 5 12 14 11 23-2 8-7 12-11 14-4-2-9-6-11-14-1-9 2-18 11-23Z" fill="#0b0812"/><path d="m24.500 36 5.500 3-4.500 1.500zM39.500 36 34 39l4.500 1.500z" fill="#ffc93c"/></svg>`;

let S = null, page = sessionStorage.getItem('page') || 'items', down = '', errs = {}, armed = '', tab = 'list', filter = 'all', scans = null, flash = '', upd = null, pageScroll = {};
const M = { q: '', group: 'Everything', n: 60, list: [], total: 0, sig: '' }, X = { text: '1 Divine', d: null, sig: '' };

/* ---------- talking to the app ---------- */
const post = (path, body) => fetch(path, { method: 'POST', headers: { 'X-Sin-Tax': 'ui', 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
async function api(path, body = {}) { const r = await post('/api/' + path, body); if (!r.ok) throw Object.assign(Error((await r.json().catch(() => ({}))).error || ''), { code: r.status }); return r.json(); }
async function act(body, where) {
  let r; try { r = await api('do', body); } catch (e) { r = { ok: false, error: 'The pricing part is restarting. Try again in a moment.' }; }
  if (where) errs[where] = r.ok ? '' : r.error || 'That didn’t work.'; else if (!r.ok && r.error) toast(r.error);
  if (r.open) open_(r.open);
  draw(); return r;
}
const open_ = u => { if (/^https:\/\//.test(u)) window.saOpenExternal ? saOpenExternal(u) : window.open(u, '_blank', 'noopener'); };
async function loop() {
  for (;;) {
    try { const s = await api('state', { v: S?.v }); down = ''; take(s); }
    catch (e) { down = e.message || (S ? 'Reconnecting to the pricing part…' : ''); draw(); await new Promise(r => setTimeout(r, 700)); }
  }
}
function take(s) {
  const was = S; S = s;
  if (scans !== null && s.scans !== scans && s.sel) {       // a new scan: show it, on the craft tab when crafting pays
    tab = s.sel.tip?.yes ? 'craft' : s.sel.rivals ? 'sale' : 'stats';
    if (page !== 'items' && !MINI) go('items');
  }
  scans = s.scans;
  if (s.flash && s.flash !== flash && (was || MINI)) toast(s.flash); flash = s.flash;
  look(); draw(); push();
}
function look() {
  const c = S.conf, r = document.documentElement; r.dataset.theme = c.theme; r.style.setProperty('--hue', (LOOKS[c.look] || LOOKS.hood)[1]); document.body.classList.toggle('still', !c.motion);
  const sig = c.theme + c.look; if (MINI || look.sig === sig) return; look.sig = sig;
  const css = getComputedStyle(document.documentElement), hex = v => { const x = document.createElement('canvas').getContext('2d'); x.fillStyle = v; x.fillRect(0, 0, 1, 1); return '#' + [...x.getImageData(0, 0, 1, 1).data].slice(0, 3).map(n => n.toString(16).padStart(2, '0')).join(''); };
  const d = document.createElement('i'); document.body.append(d); const get = v => { d.style.color = `var(${v})`; return hex(getComputedStyle(d).color); };
  post('/app/titlebar?' + new URLSearchParams({ bg: get('--side'), text: get('--text'), dark: c.theme === 'light' ? 0 : 1 })).catch(() => { }); d.remove();
}
function toast(t) { const d = document.createElement('div'); d.textContent = t; $('#toast').append(d); setTimeout(() => { d.className = 'out'; setTimeout(() => d.remove(), 260); }, 5200); }

/* ---------- drawing: change only what differs, so nothing flickers and typing is never interrupted ---------- */
function kids(a, b) {
  const keyed = new Map(); for (const c of a.children) if (c.dataset?.k) keyed.set(c.dataset.k, c);
  let cur = a.firstChild;
  for (const n of [...b.childNodes]) {
    const k = n.dataset?.k; let m = null;
    if (k) { m = keyed.get(k); keyed.delete(k); } else if (cur && !cur.dataset?.k && cur.nodeName === n.nodeName) m = cur;
    if (m && m.nodeName === n.nodeName) { if (m === cur) cur = cur.nextSibling; else a.insertBefore(m, cur); sync(m, n); } else a.insertBefore(n, cur);
  }
  while (cur) { const x = cur.nextSibling; cur.remove(); cur = x; }
}
function sync(a, b) {
  if (a.nodeType === 1 && a.hasAttribute('data-own') && b.hasAttribute('data-own')) return;      // drawn by its own code (the passive tree)
  if (a.nodeType !== 1) { if (a.nodeValue !== b.nodeValue) a.nodeValue = b.nodeValue; return; }
  const busy = document.activeElement === a, form = a.nodeName === 'INPUT', picked = a.nodeName === 'SELECT' && a.querySelector('option[selected]')?.value;
  if (form && !busy && a.getAttribute('value') !== b.getAttribute('value')) a.value = b.getAttribute('value') || '';
  if (form && busy) b.setAttribute('value', a.getAttribute('value') || '');
  for (const x of [...a.attributes]) if (!b.hasAttribute(x.name)) a.removeAttribute(x.name);
  for (const x of b.attributes) if (a.getAttribute(x.name) !== x.value) a.setAttribute(x.name, x.value);
  kids(a, b);
  if (a.nodeName === 'SELECT' && !busy) { const v = [...a.options].find(o => o.hasAttribute('selected')); if (v && v.value !== picked) a.value = v.value; }
}
let queued = false;
function draw() { if (!queued) { queued = true; queueMicrotask(() => { queued = false; paint(); }); } }
function paint() {
  const t = document.createElement('div'); t.innerHTML = MINI ? overlay() : shell(); kids($('#app'), t);
  const b = $('[data-scroll]'); if (b && b.dataset.scroll !== paint.on) { paint.on = b.dataset.scroll; b.scrollTop = pageScroll[paint.on] || 0; }
  if (S?.ready && !MINI) { if (page === 'market') market(); if (page === 'exchange') exchange(); if (page === 'builds' && B.tab === 'mine') builds(); }
  const f = $('[data-focus]'), at = f && f.form.dataset.form + cloud.step; if (at && paint.at !== at) f.focus({ preventScroll: true }); paint.at = at;      // the box to type in, when a new step opens
  if (!MINI) Tree.mount();
}
function go(p, still) { const b = $('[data-scroll]'); if (b) pageScroll[b.dataset.scroll] = b.scrollTop; page = p; armed = ''; sessionStorage.setItem('page', p); draw(); if (p === 'hideout' && !still) load(!!H.posts); if (p === 'builds' && B.tab === 'mine') builds(B.key); }

/* ---------- small pieces ---------- */
const btn = (a, label, o = {}) => `<button class="btn ${o.c || ''}" data-a="${a}" ${o.x || ''} ${o.off ? 'disabled' : ''}>${label}</button>`;
const seg = (a, on, list) => `<div class="seg" role="group">${list.map(([v, t]) => `<button data-a="${a}" data-v="${esc(v)}" class="${v === on ? 'on' : ''}" aria-pressed="${v === on}">${esc(t)}</button>`).join('')}</div>`;
const sw = (a, on, label, x = '') => `<button class="sw ${on ? 'on' : ''}" role="switch" aria-checked="${!!on}" aria-label="${esc(label)}" data-a="${a}" ${x}></button>`;
const sure = (key, a, label, ask, c = 'link quiet') => armed === key ? `<button class="link bad" data-a="${a}" data-v="${esc(key.split(':')[1] || '')}" data-full="${esc(key)}">${ask}</button>` : `<button class="${c}" data-a="arm" data-v="${esc(key)}">${label}</button>`;
const ava = (name, s = '') => { let h = 0; for (const c of name) h = (h * 31 + c.charCodeAt(0)) % 360; return `<span class="ava ${s}" style="--h:${h}">${esc(name.slice(0, 2).toUpperCase())}</span>`; };
const pct = v => Math.abs(v) < 1 ? '<span class="dim">steady</span>' : `<span class="${v > 0 ? 't-good' : 't-bad'}">${v > 0 ? '+' : '−'}${Math.round(Math.abs(v)).toLocaleString()}%</span>`;
const fail = w => errs[w] ? `<p class="err" role="alert">${esc(errs[w])}</p>` : '';
const day = (t, rough) => { const d = new Date(t * 1000), o = { month: 'short', day: 'numeric' }; return rough ? 'Around ' + d.toLocaleDateString([], o) : d.toLocaleDateString([], o) + ', ' + d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); };
const money = d => { if (!S.rates) return d.toFixed(2) + ' Divine'; for (const [n, r] of [['Divine', 1], ['Chaos', S.rates.chaos], ['Exalted', S.rates.exalted]]) { const v = d * r; if (v >= 9.5 || v >= 1 && Math.abs(Math.round(v) - v) / v <= .04 || n === 'Exalted' && v >= .5) return Math.round(v).toLocaleString() + ' ' + n; } return d > 0 ? 'under 1 Exalted' : '0'; };
const empty = (title, text, more = '') => `<div class="empty">${HOOD('big')}<h2>${title}</h2><p>${text}</p>${more}</div>`;
const priced = t => { const m = /^(.*?\d[\d,.]*)\s+(\D+)$/.exec(t); return m ? `<span>${esc(m[1])}<span class="cur">${esc(m[2])}</span></span>` : `<span>${esc(t)}</span>`; };

/* ---------- frame ---------- */
const PAGES = [['items', 'Items'], ['market', 'Market'], ['exchange', 'Exchange'], ['deals', 'Deals'], ['sales', 'Sales'], ['builds', 'Builds'], ['hideout', 'The Hideout']];
function shell() {
  if (!S) return `<div class="empty" style="padding-top:18vh">${HOOD('big')}<h2>Starting</h2><p>${down ? esc(down) : 'Getting the pricing part ready. The first start takes a few seconds longer.'}</p></div>`;
  const hot = ['notes', 'messages', 'guild', 'reports'].reduce((n, k) => n + (H.n[k] || 0), 0), fresh = S.deals.list.filter(d => !d.been).length;
  const mark = { items: [S.items.length || '', 0], market: [S.unseen || '', 1], deals: [fresh || '', 0], hideout: [hot || '', 1] }, a = S.account;
  return `<div class="shell"><nav class="side"><div class="brand">${HOOD('')}<span>Sin Tax</span></div>
    ${PAGES.map(([k, t]) => `<button class="nav ${page === k ? 'on' : ''}" data-a="go" data-v="${k}" title="${t}" ${page === k ? 'aria-current="page"' : ''}>${I(k)}<span>${t}</span>${mark[k]?.[0] ? `<b class="${mark[k][1] ? 'hot' : ''}">${mark[k][0]}</b>` : ''}</button>`).join('')}
    <div class="gap"></div>
    ${upd?.state === 'available' ? `<button class="nav on" data-a="update">${I('up')}<span>Update to ${esc(upd.version)}</span></button>` : upd?.state === 'downloading' ? `<div class="nav"><i class="spin"></i><span>Updating</span></div>` : ''}
    <button class="nav ${page === 'settings' ? 'on' : ''}" data-a="go" data-v="settings" title="Settings">${I('settings')}<span>Settings</span></button>
    <div class="sidecard">
      <div class="r"><span>Overlay</span>${sw('overlay', S.conf.overlay, 'Overlay window')}</div>
      <div class="r"><span class="dot t-${a.state === 'in' ? 'good' : a.state === 'wait' ? 'look' : 'dim'}"></span><span class="cut">${esc(a.t)}</span></div>
      ${btn(a.state === 'in' ? 'trade_site' : 'sign_in', esc(a.button), { c: a.state === 'in' ? 'sm line' : 'sm' })}
      <div class="live">${down ? esc(down) : `<span class="t-${S.status.tone === 'good' ? 'dim' : S.status.tone}">${esc(S.status.t)}</span>`}</div>
    </div></nav>
    <main class="main"><div class="page" data-k="p-${page}">${{ items: vItems, market: vMarket, exchange: vExchange, deals: vDeals, sales: vSales, builds: vBuilds, hideout: vHideout, settings: vSettings }[page]()}</div></main></div>`;
}
const head = (t, sub, end = '') => `<header class="head"><div><h1>${t}</h1><p>${sub}</p></div>${end ? `<div class="end">${end}</div>` : ''}</header>`;

/* ---------- items ---------- */
const ROW = i => `<button class="item ${S.sel?.id === i.id ? 'on' : ''}" data-k="i${i.id}" data-a="select" data-id="${i.id}"><span class="n cut">${esc(i.title)}</span><span class="p t-${i.tone}">${esc(i.short)}</span><span class="s cut">${esc(i.cls)}</span><span class="m">${i.due ? '<span class="t-look">New price</span>' : i.listed ? '<span class="t-listed">Listed</span>' : i.craft ? '<span class="t-low">Crafting</span>' : ''}</span></button>`;
function vItems() {
  const s = S.sums, sum = [s.sell && s.sell + ' to sell', s.shop && s.shop + ' listed', s.due && `${s.due} need${s.due === 1 ? 's' : ''} a new price`].filter(Boolean).join(' · ');
  const ok = { all: () => 1, sell: i => ['sell', 'low', 'look'].includes(i.tone) && !i.listed, shop: i => i.listed }[filter], rows = S.items.filter(ok), loose = S.items.filter(i => !i.listed && !i.craft).length;
  const h = head('Items', sum || 'Everything you copy in game with Ctrl+C lands here.');
  if (!S.items.length) return h + `<div class="body">${empty('Show me an item', 'Hover an item in game and press <kbd>Ctrl</kbd> <kbd>C</kbd>. You get what to do with it, and for how much.', S.first ? '<p class="small" style="margin-top:18px">Used Sin Tax before? You can bring your items and sales over in Settings.</p>' : '')}</div>`;
  return h + `<div class="items"><div class="list"><div class="bar">${seg('filter', filter, [['all', 'All'], ['sell', 'To sell'], ['shop', 'Listed']])}${loose ? sure('clear', 'clear', 'Clear', `Clear ${loose}?`) : ''}</div>
    <div class="scroll">${rows.map(ROW).join('') || `<p class="dim" style="padding:14px 12px">${filter === 'shop' ? 'Nothing listed. Press Listed on an item once it is in your shop.' : 'Nothing worth selling right now.'}</p>`}</div></div>
    <div class="detail" data-k="d${S.sel?.id}">${S.sel ? detail(S.sel) : empty('Pick an item', 'Choose one on the left, or copy a new one in game.')}</div></div>`;
}
function detail(d) {
  const parts = { guide: guide(d), sale: sale(d), stats: stats(d) }, n = Object.values(parts).filter(Boolean).length;
  return hero(d) + `<div class="cols ${n === 3 ? 'three' : ''}">${n === 3 ? `<div class="col split"><div>${parts.sale}</div><div>${parts.guide}</div></div><div>${parts.stats}</div>` : Object.values(parts).filter(Boolean).map(x => `<div>${x}</div>`).join('')}</div>`;
}
function hero(d, mini) {
  const h = d.hint, t = d.tip;
  return `<section class="hero" data-k="h${d.id}"><div class="t"><div><h2>${esc(d.title)}</h2><span class="dim small">${esc(d.sub)}${d.since ? ` · listed ${esc(d.since)} ago` : ''}</span></div>${mini ? '' : `<div class="chips">${d.stats.tags.map(x => `<span class="tag ${x.tone}">${esc(x.t)}</span>`).join('')}</div>`}</div>
    ${d.ready ? `<p class="lead">${esc(d.small || 'My advice')}</p><div class="big t-${d.tone}">${priced(d.big)}${h ? `<div class="hint">${I(h.dir > 0 ? 'up' : h.dir < 0 ? 'down' : 'same')}<div>${esc(h.t)} <span>${esc(h.sub)}</span></div></div>` : ''}</div>
    ${t ? `<div class="tip ${t.yes ? '' : 'no'}">${I(t.yes ? 'craft' : 'no')}<span>${esc(t.t)}</span></div>` : ''}
    ${mini ? '' : `<div class="why">${d.why.map(w => `<p>${esc(w)}</p>`).join('')}</div>`}
    ${d.track ? `${d.modes ? `<div style="margin-top:18px">${seg('mode', d.mode, [['fast', 'Fast sale'], ['', 'Balanced'], ['max', 'Most profit']])}</div>` : ''}
      <div class="act"><input class="field price" data-k="price${d.id}${d.listed}" id="price" value="${esc(d.want)}" aria-label="Price" data-enter="list" spellcheck="false">
      ${btn('list', d.listed ? 'Change price' : 'Listed', { c: !d.listed || d.due ? 'go' : '' })}${btn('sold', 'Sold', { c: d.listed && !d.due ? 'go' : '' })}</div>${fail('price')}` : ''}
    ${mini ? '' : `<div class="act" style="gap:18px;margin-top:16px">${d.find ? btn('find', 'Look it up on the market', { c: 'line sm' }) : ''}<button class="link quiet small" data-a="discard">Remove from list</button></div>`}` : `<div class="wait"><i class="spin"></i>${esc(S.status.t)}</div>`}</section>`;
}
function sale(d) {
  const r = d.rivals; if (!r) return '';
  return `<section class="card"><h3>${r.checked ? (r.rows.length ? r.total + ' for sale' : 'None for sale') : 'For sale'}${r.checked ? `<span class="end">checked ${esc(r.checked)} ago</span>` : ''}</h3>
    ${r.on ? `<p class="dim small" style="margin-top:4px">${esc(r.on)}${r.missed ? ` Not counted: ${esc(r.missed)}.` : ''}</p>` : ''}
    ${r.rows.length ? `<div class="rows" style="margin-top:10px">${r.rows.map(x => `<div class="rival"><b>${esc(x.price)}</b><span class="small ${x.stale ? 't-look' : 'dim'}">${x.age ? `listed ${esc(x.age)} ago` : ''}</span></div>`).join('')}</div>` : ''}
    ${r.msg ? `<div class="wait">${r.busy ? '<i class="spin"></i>' : ''}<span>${esc(r.msg)}</span></div>` : ''}
    ${r.busy ? '' : `<div class="act" style="margin-top:14px">${btn('look', r.checked ? 'Check again' : 'Check now', { c: 'sm' })}${r.link ? btn('result', 'Trade site ' + I('out'), { c: 'sm line' }) : ''}</div>`}</section>`;
}
function stats(d) {
  if (!d.stats.groups.length) return '';
  return `<section class="card"><h3>Stats</h3>${d.stats.groups.map(g => `<div class="grp"><div class="gh"><span>${g.name}</span><span>${g.count || ''}</span></div>${g.mods.map(m => `<div class="mod">${m.lines.map((l, n) => `<div class="l"><span>${esc(l.text)}</span>${n ? '' : (m.kind ? `<span class="tier ${m.kind === 'fractured' ? 'top' : ''}">${m.kind[0].toUpperCase() + m.kind.slice(1)}</span>` : '') + (m.tier ? `<span class="tier ${m.tier === 1 ? 'top' : ''}">T${m.tier}</span>` : '')}</div>
    ${l.at === null ? '' : `<div class="meter" title="${esc(l.word)}"><span>${esc(l.lo)}</span><i style="--at:${Math.max(.02, l.at)};--c:var(--${l.at >= 2 / 3 ? 'gold' : l.at >= 1 / 3 ? 'accent' : 'bad'})"></i><span>${esc(l.hi)}</span></div>`}${l.note ? `<span class="small t-look">${esc(l.note)}</span>` : ''}`).join('')}</div>`).join('')}</div>`).join('')}</section>`;
}
function guide(d) {
  const g = d.guide; if (!g) return '';
  return `<section class="card guide"><h3>${g.kind === 'craft' ? 'Next crafting step' : 'Crafting'}${g.cost ? `<span class="end">about ${esc(g.cost)}</span>` : ''}</h3><p class="ttl">${esc(g.title)}</p>${g.lines.map(l => `<p>${esc(l)}</p>`).join('')}
    ${g.steps.length ? `<ol>${g.steps.map(s => `<li>${esc(s)}</li>`).join('')}</ol>` : ''}${g.note ? `<p class="dim small" style="margin-top:12px">${esc(g.note)}</p>` : ''}
    ${g.kind === 'craft' && g.cost ? g.waiting ? '<p class="t-listed" style="margin-top:14px">Written down. Copy it again in game to see what you got.</p>' : `<div class="act">${btn('use', 'I used it')}</div>` : ''}
    ${d.spent ? `<p class="dim small" style="margin-top:12px">Spent ${esc(d.spent)} on it so far. <button class="link" data-a="unuse">Undo</button></p>` : ''}</section>`;
}

/* ---------- market ---------- */
async function market() {
  const sig = [M.q, M.group, M.n, S.v].join('|'); if (sig === M.sig) return; M.sig = sig;
  try { const r = await api('market', { q: M.q, group: M.group, n: M.n }); if (M.sig === sig) { Object.assign(M, r); draw(); } } catch (e) { M.sig = ''; }
}
function vMarket() {
  return head('Market', 'Live prices for uniques, currency, runes, gems and tablets.') + `<div class="tools"><label class="find">${I('market')}<input class="field" id="mq" value="" placeholder="Search" aria-label="Search the market" data-input="mq" spellcheck="false"></label><div class="chips">${S.options.groups.map(g => `<button class="chip ${M.group === g ? 'on' : ''}" data-a="group" data-v="${esc(g)}">${esc(g)}${g === 'Watching' && S.unseen ? ' · ' + S.unseen : ''}</button>`).join('')}</div><span class="faint small">${M.total.toLocaleString()} items</span></div>
    <div class="body" data-scroll="market">${M.list.length ? `<div class="grid">${M.list.map(x => `<article class="good" data-k="${esc(x.key)}"><div class="top"><b class="cut" title="${esc(x.name)}">${esc(x.name)}</b>${x.star === null ? '' : `<button class="star ${x.star ? 'on' : ''}" data-a="star" data-v="${esc(x.key)}" aria-pressed="${x.star}" aria-label="Watch ${esc(x.name)}" title="Tell me when its price moves a lot">${I('star')}</button>`}</div><span class="dim small cut">${esc(x.sub)}&nbsp;</span>
      <div class="f"><span class="p">${esc(x.price)}</span><span class="e small">${pct(x.trend)}</span></div><div class="b"><button class="link" data-a="open" data-v="${esc(x.link)}">Trade site</button><span class="${x.news ? (x.news.pct > 0 ? 't-good' : 't-bad') : 't-look'}">${x.news ? `${x.news.pct > 0 ? 'Up' : 'Down'} ${Math.abs(x.news.pct)}% on ${day(x.news.when).split(',')[0]}` : esc(x.note)}</span></div></article>`).join('')}</div>${M.total > M.list.length ? `<div style="text-align:center;margin-top:22px">${btn('more', 'Show more')}</div>` : ''}`
      : S.ready ? empty(M.group === 'Watching' && !M.q ? 'Nothing watched yet' : 'No matches', M.group === 'Watching' && !M.q ? 'Press the star on anything, and I’ll tell you when its price moves a lot. Valuable stacks you copy are added by themselves.' : 'Try fewer letters.') : `<div class="wait"><i class="spin"></i>${esc(S.status.t)}</div>`}</div>`;
}

/* ---------- exchange ---------- */
async function exchange() { const sig = X.text + '|' + S.v; if (sig === X.sig) return; X.sig = sig; try { const r = await api('exchange', { text: X.text }); if (X.sig === sig) { X.d = r; draw(); } } catch (e) { X.sig = ''; } }
function vExchange() {
  const d = X.d, list = (t, l) => `<section class="card flush"><h3>${t}</h3><div class="rows">${l?.map(m => `<button class="mv" data-a="lookup" data-v="${esc(m.name)}"><span class="n cut">${esc(m.name)}</span><b class="t-sell">${esc(m.price)}</b><span class="pc">${pct(m.trend)}</span></button>`).join('') || '<p class="dim">Nothing big right now.</p>'}</div></section>`;
  return head('Exchange', 'Type an amount, like 500 Exalted or 20 Orb of Alchemy.') + `<div class="body" data-scroll="exchange"><div class="wide"><input class="field exin" id="xq" value="1 Divine" aria-label="Amount" data-input="xq" spellcheck="false">
    ${d?.values ? `<p class="dim" style="margin-top:16px">${d.what ? esc(d.what) + ' is worth' : '<span class="t-bad">I don’t know that one. Check the spelling.</span>'}</p><div class="conv">${d.values.map(v => `<div class="card"><span class="dim small">${v.cur}</span><div class="v cut">${esc(v.v)}</div></div>`).join('')}</div><div class="two">${list('Rising this week', d.up)}${list('Falling this week', d.down)}</div>` : `<div class="wait"><i class="spin"></i>${esc(S.status.t)}</div>`}</div></div>`;
}

/* ---------- deals ---------- */
function vDeals() {
  const d = S.deals, c = S.conf, o = S.options, opts = (m, v) => Object.entries(m).map(([k, t]) => `<option value="${k}" ${k === v ? 'selected' : ''}>${esc(t)}</option>`).join('');
  return head('Deals', 'Things you could buy and sell again for more. You decide, and buy in game.') + `<div class="tools">
      <input class="field" id="budget" style="width:170px" value="${esc(c.budget)}" aria-label="Most to spend on one" title="Most to spend on one" data-enter="hunt" spellcheck="false">
      <select class="field" style="width:170px" data-pick="deal_kind" aria-label="Look for">${opts(o.kinds, c.deal_kind)}</select><select class="field" style="width:170px" data-pick="deal_cur" aria-label="Priced in">${opts(o.money, c.deal_cur)}</select>
      ${btn('hunt', d.on ? 'Stop' : 'Find deals', { c: d.on ? '' : 'go' })}${d.busy ? `<span class="dim" style="display:flex;gap:10px;align-items:center"><i class="spin"></i>${esc(d.line)}</span>${d.of ? `<div class="prog"><i style="width:${Math.round(d.done / d.of * 100)}%"></i></div>` : ''}` : d.line ? `<span class="t-look">${esc(d.line)}</span>` : ''}${fail('hunt')}</div>
    <div class="body" data-scroll="deals"><div class="wide">${d.list.length ? `<div class="tbl rows">${d.list.map(x => `<div class="tr ${x.been ? 'been' : ''}" data-k="${x.key}"><div class="n"><b>${esc(x.name)}</b> <span class="dim">${esc(x.sub)}</span><div class="s">${[x.been && `<span class="t-listed">Opened ${esc(x.been)} ago</span>`, x.odd && '<span class="t-look">Far cheaper than the rest, so check why</span>', ...x.note.map(esc), `seen ${esc(x.seen)} ago`].filter(Boolean).join(' · ')}</div></div>
      <div class="amt" style="color:var(--text)">${esc(x.buy)}<small>to buy</small></div><div class="amt">+${esc(x.gain)}<small>sell for ${esc(x.sell)}</small></div>${btn('deal', x.been ? 'Open again' : 'Open', { c: x.been ? 'sm line' : 'sm', x: `data-v="${x.key}"` })}</div>`).join('')}</div>
      <p class="faint small" style="margin-top:14px">Check the stats before you buy: a bad roll is often why it’s cheap. Good ones go fast, so some will be gone.${d.demand ? ' Sales per day are estimates from poe2fun.com.' : ''}</p>` : empty(d.on ? 'Looking' : 'Find something to flip', esc(d.empty || 'Set the most you’d spend on one thing and press Find deals. I look at what was just put up for sale and show what costs well under the next cheapest one like it.'))}</div></div>`;
}

/* ---------- sales, yours and friends' ---------- */
const sum = l => l.map(([t, v, s]) => `<div><span>${t}</span><b class="${s || ''}">${v}</b></div>`).join('');
function vSales() {
  const s = S.sales; return head('Sales', esc(s.note), btn('hview', 'Friends’ sales', { x: 'data-v="friends"' })) + `<div class="body" data-scroll="sales"><div class="wide">${mine(s)}</div></div>`;
}
function mine(s) {
  if (!s.rows.length) return empty('No sales yet', 'Press Sold on an item, or sign in to the trade site in Chrome and they come in by themselves.');
  return `<div class="sums">${sum([['Earned', esc(s.earned), 't-sell'], ['Last 7 days', esc(s.week)], ['Items sold', s.count], ...(s.usual ? [['Usual time to sell', esc(s.usual)]] : []), ...(s.craft ? [['From crafting', esc(s.craft)]] : [])])}</div>
    <div class="tbl rows">${s.rows.map(x => `<div class="tr" data-k="${x.key}"><div class="n"><b>${esc(x.title)}</b><div class="s">${[day(x.sold, x.rough), x.took && 'took ' + esc(x.took), x.made && 'crafting ' + (x.made[0] === '-' ? 'lost ' + esc(x.made.slice(1)) : 'made ' + esc(x.made))].filter(Boolean).join(' · ')}</div></div><div class="amt">${esc(x.text)}</div>
      <div class="ops">${cloud.me ? `<button class="link quiet" data-a="brag" data-v="${x.key}">Post</button>` : ''}<button class="link quiet ${x.lucky ? 'lit' : ''}" data-a="lucky" data-v="${x.key}" aria-pressed="${x.lucky}" title="A lucky sale counts as earned but never sets a price">${x.lucky ? 'Lucky' : 'Lucky?'}</button>${x.undo ? `<button class="link quiet" data-a="undo_sale" data-v="${x.key}">Undo</button>` : sure('del:' + x.key, 'undo_sale', 'Delete', 'Sure?')}</div></div>`).join('')}</div>
    <p class="faint small" style="margin-top:14px">${s.left ? `After ${s.left} more sale${s.left === 1 ? '' : 's'} with a known time to sell, I start fine-tuning prices to how fast yours go.` : 'Prices are fine-tuned to how fast yours sell.'}</p>`;
}
function friends() {
  const c = cloud; if (!c.me) return account();
  const pals = c.people.filter(p => p.state === 'friend'), name = Object.fromEntries(pals.map(p => [p.id, p.name])), week = Date.now() - 7 * 864e5;
  const own = S.sales.rows.map(r => ({ user_id: 'me', key: r.key, title: r.title, price: r.text, divine: r.div, at: r.sold * 1000 })), all = [...c.sales.map(r => ({ ...r, divine: +r.divine, at: +new Date(r.sold_at) })), ...own].sort((a, b) => b.at - a.at), face_ = Object.fromEntries(pals.map(p => [p.id, p]));
  const list = all.filter(r => c.who === 'all' || r.user_id === c.who), wk = id => all.filter(r => r.user_id === id && r.at > week).reduce((n, r) => n + r.divine, 0);
  const people = [{ id: 'me', name: c.me.name, me: 1 }, ...pals].map(p => ({ ...p, w: wk(p.id) })).sort((a, b) => b.w - a.w);
  return `${c.offline ? `<div class="note" style="margin-bottom:16px">${I('warn')}${esc(c.offline)}</div>` : ''}<div class="friends"><div>
    ${pals.length ? `<div class="chips" style="margin-bottom:14px"><button class="chip ${c.who === 'all' ? 'on' : ''}" data-a="who" data-v="all">Everyone</button>${people.map(p => `<button class="chip ${c.who === p.id ? 'on' : ''}" data-a="who" data-v="${p.id}">${p.me ? 'Me' : esc(p.name)}</button>`).join('')}</div>
      ${list.length ? `<div class="tbl rows">${list.slice(0, 300).map(r => `<div class="tr" data-k="${esc(r.user_id + r.key)}">${face(r.user_id === 'me' ? c.me : face_[r.user_id])}<div class="n"><b>${esc(r.title)}</b><div class="s">${r.user_id === 'me' ? 'You' : esc(name[r.user_id])} · ${day(r.at / 1000)}</div></div><div class="amt">${esc(r.price)}</div></div>`).join('')}</div>` : '<p class="dim">No sales to show yet.</p>'}`
      : empty('Add your first friend', 'Type the name they picked in Sin Tax. Once they accept, you see each other’s sales here.')}</div>
    <aside class="col">
      <section class="card"><h3>Share my sales${sw('share', S.conf.share, 'Share my sales', 'style="margin-left:auto"')}</h3><p class="dim small" style="margin-top:6px">${S.conf.share ? 'Friends see what you sold, for how much and when. Turning this off removes your copy from the server.' : 'Off. Friends can’t see your sales until you turn this on.'}</p></section>
      ${pals.length ? `<section class="card"><h3>Last 7 days</h3><div class="rows" style="margin-top:8px">${people.map(p => `<div class="person">${face(p.me ? c.me : p)}<span class="n cut">${p.me ? 'You' : esc(p.name)}</span><b class="t-sell">${p.w ? money(p.w) : '0'}</b></div>`).join('')}</div></section>` : ''}
      <section class="card"><h3>Friends</h3><form class="act" style="margin-top:12px;flex-wrap:nowrap" data-form="add"><input class="field" name="name" placeholder="Their name" aria-label="Friend’s name" autocomplete="off" spellcheck="false" maxlength="20">${btn('', c.busy === 'add' ? '<i class="spin"></i>' : 'Add', { off: c.busy })}</form>${c.err ? `<p class="err" role="alert">${esc(c.err)}</p>` : c.info ? `<p class="t-good small" style="margin-top:8px">${esc(c.info)}</p>` : ''}
        <div class="rows" style="margin-top:8px">${c.people.map(p => `<div class="person" data-k="${p.fid}">${face(p)}<div class="n"><div class="line">${who(p)}</div>${p.state === 'asks' ? '<span class="small t-listed">wants to be friends</span>' : p.state === 'asked' ? '<span class="small dim">not accepted yet</span>' : ''}</div>${p.state === 'asks' ? btn('accept', 'Accept', { c: 'sm go', x: `data-v="${p.fid}"` }) : p.state === 'friend' ? `<button class="link small" data-a="chat" data-v="${p.id}">Message</button>` : ''}<span class="small">${sure('drop:' + p.fid, 'drop', p.state === 'asks' ? 'Decline' : p.state === 'asked' ? 'Cancel' : 'Remove', 'Sure?')}</span></div>`).join('')}</div></section>
      <p class="faint small">You are <b>${esc(c.me.name)}</b>. Your email is never shown. <button class="link" data-a="go" data-v="settings">Account</button></p></aside></div>`;
}
const six = () => `<div class="six"><input name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" aria-label="6-digit code" data-six data-focus></div>`;
const scan = e => `<img class="qr" src="${esc(e.qr)}" alt="Code to scan"><ol class="how"><li>Open Google Authenticator, Microsoft Authenticator, Authy or any other authenticator app.</li><li>Scan the square, or type this in: <b>${esc(e.secret.replace(/(.{4})(?=.)/g, '$1 '))}</b></li><li>Type the 6 digits the app shows.</li></ol><p class="dim small" style="margin:0 0 14px">Keep a copy of that key somewhere safe. It gets you back in if you lose your phone.</p>`;
function account() {
  const c = cloud, b = c.busy, wait = '<i class="spin"></i>', msg = c.err ? `<p class="err" role="alert">${esc(c.err)}</p>` : c.info ? `<p class="t-good small">${esc(c.info)}</p>` : '';
  if (!CLOUD.key) return empty('The Hideout isn’t connected yet', 'This copy has no server set up.');
  if (c.s && !c.step && !c.err) return `<div class="wait">${wait}Signing in</div>`;
  const box = (t, p, body) => `<div class="card" data-k="acc-${c.step}" style="max-width:400px;margin:${c.step === 'protect' ? 0 : '5vh'} auto 24px;padding:28px"><h3 style="font-size:20px">${t}</h3><p class="dim" style="margin:6px 0 18px">${p}</p>${body}</div>`;
  if (c.s && !c.step) return box('Couldn’t sign in', esc(c.err), `<div class="act">${btn('retry', 'Try again', { c: 'go' })}${btn('signout', 'Sign out')}</div>`);
  const other = `<button type="button" class="link quiet small" data-a="signout" style="justify-self:center">${c.reset ? 'Cancel' : 'Use another account'}</button>`, go_ = t => btn('', b ? wait : t, { c: 'go', off: b });
  if (c.step === 'code') return box('Enter your code', 'Open your authenticator app and type the 6 digits for Sin Tax.', `<form class="form" data-form="code">${six()}${msg}${go_('Continue')}${other}</form>`);
  if (c.step === 'protect' && c.enrol) return box('Protect your account', 'With an authenticator app, a stolen password isn’t enough to get in.', scan(c.enrol) + `<form class="form" data-form="two">${six()}${msg}${go_('Turn on')}<button type="button" class="link quiet small" data-a="twoskip" style="justify-self:center">Skip for now</button></form><p class="faint small" style="margin-top:16px;text-align:center">You can turn this on or off later in Settings.</p>`);
  if (c.step === 'forgot') return box('Reset your password', 'Type your account’s email and we’ll send you a code.', `<form class="form" data-form="forgot"><label>Email<input class="field" name="email" type="email" autocomplete="email" value="${esc(c.email)}" data-focus required></label>${msg}${go_('Send the code')}<button type="button" class="link quiet small" data-a="step" data-v="in" style="justify-self:center">Back to sign in</button></form>`);
  if (c.step === 'mail') return box('Check your email', `Type the code we sent to <b style="color:var(--text)">${esc(c.email)}</b>.`, `<form class="form" data-form="mailed"><input class="field code" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="12" aria-label="Code from the email" data-focus required>${msg}${go_('Continue')}<button type="button" class="link quiet small" data-a="step" data-v="forgot" style="justify-self:center">Send another code</button></form>`);
  if (c.step === 'newpass') return box('Pick a new password', 'Use 10 characters or more. Everywhere else you were signed in gets signed out.', `<form class="form" data-form="newpass"><label>New password<input class="field" name="password" type="password" autocomplete="new-password" data-focus required></label>${msg}${go_('Save and sign in')}${other}</form>`);
  const up = c.step !== 'in', email = `<label>Email<input class="field" name="email" type="email" autocomplete="email" value="${esc(c.email)}" required></label>`;
  return box(up ? 'Come on in' : 'Welcome back', up ? 'Make an account for The Hideout. Others only see the name you pick, never your email.' : 'Sign in to The Hideout.', `<form class="form" data-form="${up ? 'up' : 'in'}">${up ? '<label>Name others see<input class="field" name="name" autocomplete="nickname" maxlength="20" spellcheck="false" required></label>' : ''}${email}<label>Password<input class="field" name="password" type="password" autocomplete="${up ? 'new' : 'current'}-password" required></label><div class="line" style="justify-content:space-between"><button type="button" class="line" role="checkbox" aria-checked="${c.stay}" data-a="stay"><span class="tick ${c.stay ? 'on' : ''}"></span>Keep me logged in</button>${up ? '' : '<button type="button" class="link small" data-a="step" data-v="forgot">Forgot password?</button>'}</div>${msg}${go_(up ? 'Create account' : 'Sign in')}<button type="button" class="link small" data-a="step" data-v="${up ? 'in' : ''}" style="justify-self:center">${up ? 'I already have an account' : 'Make a new account'}</button></form>`);
}

/* ---------- settings ---------- */
const opt = (t, d, ctl) => `<div class="opt"><div class="n"><b>${t}</b>${d ? `<span>${d}</span>` : ''}</div>${ctl}</div>`;
function vSettings() {
  const c = S.conf, k = cloud, on = k.me;
  const two = !on ? '' : k.enrol ? `<div class="card" style="margin:8px 0 14px;max-width:460px"><h3 style="margin-bottom:14px">Turn on two-step sign-in</h3>${scan(k.enrol)}<form class="form" data-form="two">${six()}${k.err ? `<p class="err">${esc(k.err)}</p>` : ''}<div class="act" style="margin:0">${btn('', k.busy ? '<i class="spin"></i>' : 'Turn on', { c: 'go', off: k.busy })}<button type="button" class="btn" data-a="twocancel">Cancel</button></div></form></div>` : '';
  return head('Settings', 'Everything saves by itself.') + `<div class="body" data-scroll="settings"><div class="set">
    <section><h2>Pricing</h2><div class="rows">${opt('League', 'Change this when a new league starts.', `<input class="field" value="${esc(c.league)}" data-conf="league" aria-label="League" spellcheck="false">`)}
      ${opt('Smallest sale worth a slot', S.rates ? `In Chaos. Below this I say break it down, and never under 1 Exalted. 1 Divine is ${Math.round(S.rates.chaos * 10) / 10} Chaos or ${Math.round(S.rates.exalted)} Exalted.` : 'In Chaos.', `<input class="field" value="${esc(c.min_chaos)}" data-conf="min_chaos" inputmode="decimal" aria-label="Smallest sale in Chaos">`)}
      ${opt('Check button', 'Hover an item and press this instead of Ctrl+C. Pick one the game doesn’t use.', `<select class="field" data-conf="button" aria-label="Check button">${S.options.button.map(b => `<option ${b === c.button ? 'selected' : ''}>${esc(b)}</option>`).join('')}</select>`)}</div></section>
    <section><h2>Look</h2><div class="rows">${opt('Theme', '', `<select class="field" data-conf="look" aria-label="Theme">${Object.entries(LOOKS).map(([v, [t]]) => `<option value="${v}" ${v === c.look ? 'selected' : ''}>${t}</option>`).join('')}</select>`)}
      ${opt('Appearance', '', seg('theme', c.theme === 'light' ? 'light' : 'dark', [['dark', 'Dark'], ['light', 'Light']]))}${opt('Animations', '', sw('conf', c.motion, 'Animations', 'data-v="motion"'))}
      ${opt('Overlay', 'A small window that stays on top of the game.', sw('overlay', c.overlay, 'Overlay window'))}${opt('Overlay see-through', '', `<input type="range" min="50" max="100" value="${c.alpha}" data-conf="alpha" aria-label="How solid the overlay is">`)}</div></section>
    <section><h2>Chrome add-on</h2><p class="dim">Brings in live listings and your sales. In Chrome open <kbd>chrome://extensions</kbd>, turn on Developer mode, press Load unpacked and pick the add-on folder. If you already have it from the older Sin Tax, it keeps working.</p><div class="act" style="margin-top:14px">${btn('folder', 'Open the add-on folder', { x: 'data-v="addon"' })}<span class="${S.chrome ? 't-look' : 't-good'} small" style="flex:1;min-width:220px">${S.chrome ? esc(S.chrome) : 'Connected'}</span></div></section>
    <section><h2>Your account</h2>${on ? `<div class="rows">${opt(esc(on.name), `<span style="user-select:text">${esc(k.s.email)}</span>`, btn('signout', 'Sign out', { off: k.busy }))}
      ${opt('Two-step sign-in', k.factor ? 'On. You need your authenticator app to sign in.' : 'Off. Turn it on so a stolen password isn’t enough.', k.factor ? sure('twooff', 'twooff', 'Turn off', 'Turn it off?', 'btn') : k.enrol ? '' : btn('twostart', k.busy === 'two' ? '<i class="spin"></i>' : 'Turn on', { c: 'go', off: k.busy }))}${two}
      ${opt('Keep me logged in', 'Off: you sign in again each time Sin Tax opens.', sw('stay', k.stay, 'Keep me logged in'))}${opt('Show when I’m online', '', sw('showonline', pref('showonline'), 'Show when I’m online'))}${opt('Show my level', 'Your level and medals, to everyone in The Hideout.', sw('showlevel', pref('showlevel'), 'Show my level'))}
      ${k.step === 'pass' ? `<form class="opt" data-form="pass"><input class="field" style="flex:1;width:auto" name="password" type="password" autocomplete="new-password" placeholder="New password" aria-label="New password">${btn('', 'Save', { c: 'go', off: k.busy })}</form>` : opt('Password', '', btn('step', 'Change', { x: 'data-v="pass"' }))}
      ${opt('Delete account', 'Removes your account and everything you shared. Your sales on this PC stay.', sure('leave', 'leave', 'Delete', 'Delete for good?', 'btn'))}</div>${k.err && !k.enrol ? `<p class="err">${esc(k.err)}</p>` : ''}` : `<p class="dim">For The Hideout. It’s optional, and nothing leaves this PC without it.</p><div class="act" style="margin-top:14px">${btn('account', 'Sign in or sign up')}</div>`}</section>
    <section><h2>Your data</h2><div class="rows">${opt('Bring over an older Sin Tax', S.brought ? `Brought over ${S.brought[0]} items and ${S.brought[1]} sales.` : 'Replaces what is here now. A copy of it is kept.', sure('old', 'old', 'Pick its folder', 'Replace and pick?', 'btn'))}${opt('Data folder', 'Your items and sales stay on this PC.', btn('folder', 'Open', { x: 'data-v="data"' }))}
      ${opt('Version ' + APP_VERSION, upd?.disabled ? '' : upd?.state === 'available' ? `Version ${esc(upd.version)} is ready.` : upd?.state === 'error' ? 'Couldn’t check for updates.' : 'You have the newest version.', upd && !upd.disabled ? upd.state === 'available' ? btn('update', 'Update now', { c: 'go' }) : btn('checkup', upd.state === 'checking' ? '<i class="spin"></i>' : 'Check now') : '')}</div>
      <p class="faint small" style="margin-top:16px">Prices from poe.ninja and the trade site. Item search follows Exiled Exchange 2 by Kvan7; the Chrome add-on is based on poe-history-addon by Ktsierra. Not affiliated with or endorsed by Grinding Gear Games.</p></section></div></div>`;
}

/* ---------- overlay ---------- */
function overlay() {
  const bar = `<div class="top" data-drag="1">${HOOD('l')}<b>Sin Tax</b><button data-a="showmain" title="Open the main window" aria-label="Open the main window">${I('main')}</button><button data-a="overlay" title="Close the overlay" aria-label="Close the overlay">${I('x')}</button></div>`, grip = '<div class="grip" data-drag="2"></div>';
  if (!S) return `<div class="ov">${bar}<div class="in"><div class="wait"><i class="spin"></i>Starting</div></div>${grip}</div>`;
  const d = S.sel; if (!d) return `<div class="ov">${bar}<div class="in">${empty('Show me an item', 'Hover it in game and press <kbd>Ctrl</kbd> <kbd>C</kbd>.')}</div>${grip}</div>`;
  const tabs = [d.rivals && ['sale', 'For sale'], d.stats.groups.length && ['stats', 'Stats'], d.guide && ['craft', 'Craft'], d.ready && ['why', 'Why'], ['list', 'List']].filter(Boolean), t = tabs.some(x => x[0] === tab) ? tab : tabs[0][0];
  return `<div class="ov">${bar}<div class="in">${hero(d, true)}</div><div class="tabs">${tabs.map(([k, n]) => `<button data-a="tab" data-v="${k}" class="${k === t ? 'on' : ''}" aria-pressed="${k === t}">${n}</button>`).join('')}</div>
    <div class="pane" data-k="${t}${t === 'list' ? '' : d.id}">${t === 'sale' ? sale(d) : t === 'stats' ? `<div class="chips">${d.stats.tags.map(x => `<span class="tag ${x.tone}">${esc(x.t)}</span>`).join('')}</div>` + stats(d) : t === 'craft' ? guide(d) : t === 'why' ? `<div class="why">${d.why.map(w => `<p>${esc(w)}</p>`).join('')}</div><div class="act"><button class="link quiet small" data-a="discard">Remove from list</button></div>` : S.items.map(ROW).join('')}</div>${grip}</div>`;
}

/* ---------- what the buttons do ---------- */
const DO = {
  go: e => go(e.v), select: e => act({ act: 'select', id: +e.el.dataset.id }), filter: e => { filter = e.v; }, tab: e => { tab = e.v; },
  arm: e => { armed = e.v; clearTimeout(DO.t); DO.t = setTimeout(() => { armed = ''; draw(); }, 4000); },
  clear: () => act({ act: 'clear' }), discard: () => act({ act: 'discard', id: S.sel.id }), mode: e => act({ act: 'mode', id: S.sel.id, mode: e.v }), look: () => act({ act: 'look', id: S.sel.id }), use: () => act({ act: 'use', id: S.sel.id }), unuse: () => act({ act: 'unuse', id: S.sel.id }),
  find: () => act({ act: 'find', id: S.sel.id }), result: () => act({ act: 'result', id: S.sel.id }), list: () => price('list'), sold: () => price('sold'), open: e => open_(e.v),
  star: e => { const x = M.list.find(x => x.key === e.v); if (x) x.star = !x.star; act({ act: 'star', key: e.v }); }, group: e => { M.group = e.v; M.n = 60; $('.body').scrollTop = 0; }, more: () => { M.n += 90; },
  lookup: e => { M.q = e.v; M.group = 'Everything'; go('market'); setTimeout(() => { const i = $('#mq'); if (i) i.value = e.v; }); },
  hunt: () => act({ act: 'hunt', text: $('#budget').value }, 'hunt'), deal: e => act({ act: 'deal', key: e.v }), lucky: e => act({ act: 'lucky', key: e.v }), undo_sale: e => act({ act: 'undo_sale', key: e.v }),
  sign_in: () => act({ act: 'sign_in' }), trade_site: () => act({ act: 'trade_site' }), theme: e => conf('theme', e.v), conf: e => conf(e.v, !S.conf[e.v]), share: () => conf('share', !S.conf.share),
  overlay: () => { const on = MINI ? false : !S.conf.overlay; conf('overlay', on); post('/mini?kind=overlay' + (on ? '&open=1&alpha=' + Math.round(S.conf.alpha * 2.55) : '&close=1')); }, showmain: () => fetch('/show', { method: 'POST' }),
  folder: e => post('/app/folder?which=' + e.v), old: async () => { const r = await (await post('/app/pickold')).json(); if (r.dir) { const x = await act({ act: 'import', dir: r.dir }); if (x.ok) toast(`Brought over ${x.items} items and ${x.sales} sales`); } },
  update: async () => { await post('/update/install'); updates(); }, checkup: async () => { await post('/update/check'); updates(); },
  account: () => hgo('feed'), step: e => { cloud.step = e.v; cloud.err = cloud.info = ''; }, who: e => { cloud.who = e.v; }, accept: e => cloud.accept(e.v), drop: e => cloud.drop(e.v), signout: () => cloud.signOut(), retry: () => cloud.run('in', cloud.enter),
  twostart: () => cloud.twoStart(), twoskip: () => cloud.skipTwo(), stay: () => { cloud.stay = !cloud.stay; }, twocancel: () => { cloud.enrol = null; cloud.err = ''; }, twooff: () => cloud.twoOff(), leave: () => cloud.leave(),
};
const conf = (key, value) => { S.conf[key] = value; look(); return act({ act: 'conf', key, value }); };
async function price(a) { const i = $('#price'), id = S.sel.id, r = await act({ act: a, id, text: i.value }, 'price'); if (r.ok) i.blur(); if (r.ok && a === 'sold') toast('Sold. It’s in your Sales.'); }
const FORMS = { up: f => cloud.signUp(f.email.trim(), f.password, f.name.trim()), in: f => cloud.signIn(f.email.trim(), f.password), code: f => cloud.code(f.code), two: f => cloud.twoFinish(f.code), forgot: f => cloud.forgot(f.email.trim()), mailed: f => cloud.mailed(f.code), newpass: f => cloud.newpass(f.password), pass: f => cloud.password(f.password), add: f => cloud.add(f.name) };
document.addEventListener('click', e => { const el = e.target.closest('[data-a]'); if (!el || el.disabled || !DO[el.dataset.a]) return; const a = el.dataset.a; if (a !== 'arm') armed = ''; DO[a]({ v: el.dataset.v, el }); draw(); });
document.addEventListener('submit', e => { e.preventDefault(); const f = e.target; if (cloud.busy) return; if (f.dataset.form === 'in' || f.dataset.form === 'up') cloud.email = f.elements.email.value.trim(); const k = f.dataset.form; FORMS[k](Object.fromEntries(new FormData(f)))?.then(ok => { if (k === 'add' && !cloud.err || k === 'code' || k === 'two' || k === 'mailed' || ok && RESET.has(k)) f.reset(); }); });
document.addEventListener('keydown', e => { const k = e.target.dataset?.enter; if (e.key === 'Enter') { if (k === 'list') price('list'); else if (k === 'hunt') DO.hunt(); else if (e.target.dataset?.conf) e.target.blur(); } if (e.key === 'Escape') { e.target.blur?.(); armed = ''; draw(); } if ((e.ctrlKey || e.metaKey) && e.key === 'f' && S && !MINI) { e.preventDefault(); if (page !== 'market') go('market'); setTimeout(() => $('#mq')?.focus()); } });
let typing; document.addEventListener('input', e => { if (e.target.dataset.six !== undefined) { const el = e.target, v = el.value.replace(/\D/g, '').slice(0, 6); if (v !== el.value) el.value = v; if (v.length === 6 && !cloud.busy) el.form.requestSubmit(); return; } const k = e.target.dataset.input, v = e.target.value; if (e.target.dataset.conf === 'alpha') { post('/mini?kind=overlay&alpha=' + Math.round(v * 2.55)); return; } if (!k) return; clearTimeout(typing); typing = setTimeout(() => { if (k === 'mq') { M.q = v; M.n = 60; market(); } else { X.text = v; exchange(); } }, 90); });
document.addEventListener('change', async e => { const c = e.target.dataset.conf, p = e.target.dataset.pick; if (p) act({ act: 'deal_pick', key: p, value: e.target.value }); if (c) { const v = c === 'alpha' ? +e.target.value : e.target.value, r = await act({ act: 'conf', key: c, value: v }); if (!r.ok) e.target.value = S.conf[c]; } });
document.addEventListener('pointerdown', e => { const d = e.target.closest('[data-drag]'); if (d && e.button === 0 && !e.target.closest('button') && window.saDrag) { e.preventDefault(); saDrag(d.dataset.drag === '2'); } });
const oops = m => { const k = String(m).slice(0, 400); if (oops.last !== k) { oops.last = k; post('/app/errlog', { msg: k }).catch(() => { }); } };
addEventListener('error', e => oops(e.message + ' ' + (e.error?.stack || ''))); addEventListener('unhandledrejection', e => oops(e.reason?.stack || e.reason));
async function updates() { try { upd = await (await fetch('/update/status')).json(); draw(); if (['checking', 'downloading', 'ready'].includes(upd.state)) setTimeout(updates, 1000); } catch (e) { } }

draw(); loop();
if (!MINI) {
  updates(); setInterval(updates, 60000);
  cloud.load(); if (cloud.s && CLOUD.key) cloud.run('in', cloud.enter); setInterval(() => { if (!document.hidden) cloud.poll(); }, 60000);
  (async () => { while (!S) await new Promise(r => setTimeout(r, 100)); if (S.conf.overlay) post('/mini?kind=overlay&open=1&alpha=' + Math.round(S.conf.alpha * 2.55)); })();
}
