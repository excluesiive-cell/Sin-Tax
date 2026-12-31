/* ---------- the passive tree: our own drawing of the official layout ---------- */
const Tree = {
  d: null, err: '', b: null, on: new Map(), v: null, hov: -1, q: '', hits: null, big: false,
  async load() {
    if (this.d || this.busy) return; this.busy = true; this.err = '';
    try {
      const d = await api('tree', {}); if (!d.nodes) throw 0; d.at = { ...d.also };
      d.nodes.forEach((n, i) => { n.i = i; d.at[n[0]] = d.at[n[1]] = i; }); this.d = d; this.b = null;
    } catch (e) { this.err = 'The tree could not be loaded.'; }
    this.busy = false; draw();
  },
  /* what this build took */
  use(b) {
    const d = this.d, id = x => d.at[x] ?? d.at[x + '_'] ?? d.at[String(x).replace(/_+$/, '')]; this.b = b; this.on = new Map(); this.lost = 0; this.quest = [];
    const a = d.asc[b.ascend]; this.asc = a?.[0] || ''; this.cls = a?.[1] || b.cls; this.swap = { ...d.swap[this.cls], ...d.swap[b.ascend] };
    for (const x of b.nodes) { const i = id(x); if (i === undefined) { this.lost++; continue; } const n = d.nodes[i]; if (n[5] === 7 && /^Quest/.test(n[1])) this.quest.push(i); else if (!n[7] || n[7] === this.asc) this.on.set(i, {}); else this.lost++; }
    for (const k of ['w1', 'w2', 'str', 'dex', 'int']) for (const x of b.marks?.[k] || []) { const m = this.on.get(id(x)); if (m) m[k] = true; }
    for (const it of b.items) if (it.node) { const m = this.on.get(id(it.node)); if (m) m.jewel = it; }
    const s = d.start[this.cls]; if (s !== undefined) this.on.set(s, { start: true });
    this.shape(); this.v = null; this.hov = -1; this.seek(''); if (this.h) { $('input', this.h).value = ''; $('.ttip', this.h).hidden = true; }
  },
  /* positions, with the build's ascendancy moved into the middle like in the game */
  shape() {
    const d = this.d, mine = d.nodes.filter(n => this.asc && n[7] === this.asc), xs = mine.map(n => n[3]), ys = mine.map(n => n[4]), X = (Math.min(...xs) + Math.max(...xs)) / 2, Y = (Math.min(...ys) + Math.max(...ys)) / 2;
    const k = mine.length ? Math.min(1, 1750 / Math.hypot(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) * 1.12) : 1, R = [36, 62, 92, 60, 0, 36, 66, 62];
    this.p = d.nodes.map((n, i) => n[7] ? n[7] === this.asc ? { x: (n[3] - X) * k, y: (n[4] - Y) * k, r: R[n[5]] * k * 1.15 } : null : n[8] && n[8] !== this.asc || n[5] === 7 && !this.on.has(i) || n[5] === 6 && !this.on.has(i) ? null : { x: n[3], y: n[4], r: R[n[5]] });
    this.start = d.start[this.cls]; this.off = new Path2D(); this.nodes = new Path2D(); this.rings = new Path2D(); this.lit = [];
    for (const e of d.edges) {
      const [i, j] = e, a = this.p[i], b = this.p[j]; if (!a || !b) continue; const A = this.on.get(i), B_ = this.on.get(j), hit = A && B_, path = hit ? new Path2D() : this.off;
      path.moveTo(a.x, a.y);
      if (e.length > 2) {
        const mid = d.nodes[i][7], cx = mid ? (e[2] - X) * k : e[2], cy = mid ? (e[3] - Y) * k : e[3], r = Math.hypot(a.x - cx, a.y - cy), s = Math.atan2(a.y - cy, a.x - cx), t = Math.atan2(b.y - cy, b.x - cx);
        if (Math.abs(r - Math.hypot(b.x - cx, b.y - cy)) < r * .06) path.arc(cx, cy, r, s, t, ((t - s) % 6.283185 + 9.424778) % 6.283185 - 3.141593 < 0); else path.lineTo(b.x, b.y);
      } else path.lineTo(b.x, b.y);
      if (hit) this.lit.push([path, A.start ? this.tone(B_) : this.tone(A) || this.tone(B_)]);
    }
    this.p.forEach((p, i) => { if (!p || !p.r || this.on.has(i)) return; const to = d.nodes[i][5] === 0 || d.nodes[i][5] === 5 ? this.nodes : this.rings; to.moveTo(p.x + p.r, p.y); this.dot(to, p, d.nodes[i][5]); });
  },
  tone: m => m.w1 && !m.w2 ? 'w1' : m.w2 && !m.w1 ? 'w2' : '',
  dot(c, p, kind, r = p.r) { if (kind === 2) { c.moveTo(p.x, p.y - r); c.lineTo(p.x + r, p.y); c.lineTo(p.x, p.y + r); c.lineTo(p.x - r, p.y); c.closePath(); } else if (kind === 3) c.roundRect(p.x - r * .85, p.y - r * .85, r * 1.7, r * 1.7, r * .3); else { c.moveTo(p.x + r, p.y); c.arc(p.x, p.y, r, 0, 6.2832); } },
  text(i) { const n = this.d.nodes[i], s = this.swap[i]; return { name: s ? s[0] : n[2], stats: s ? s[1] : n[6] }; },

  /* the page around it */
  view(b) {
    if (!this.d) { if (!this.err) this.load(); return this.err ? `<p class="err" role="alert">${this.err}</p>` : waiting; }
    if (this.b !== b) this.use(b);
    const own = [...this.on.keys()], pick = k => own.filter(i => this.d.nodes[i][5] === k && !this.d.nodes[i][7]).sort((a, c) => this.text(a).name.localeCompare(this.text(c).name)), any = k => own.some(i => this.tone(this.on.get(i)) === k);
    const list = (t, l) => l.length ? `<h3 class="sec">${t}</h3><div class="tlist">${l.map(i => `<button class="chip" data-a="treego" data-v="${i}" data-k="t${i}">${esc(this.text(i).name)}</button>`).join('')}</div>` : '';
    return `<div class="tree" data-own data-k="tree"></div><div class="tkey small dim"><span><i></i>Taken</span>${any('w1') ? '<span><i class="w1"></i>Weapon set 1 only</span>' : ''}${any('w2') ? '<span><i class="w2"></i>Weapon set 2 only</span>' : ''}${this.lost ? `<span>${this.lost} passive${this.lost > 1 ? 's' : ''} in this build ${this.lost > 1 ? 'are' : 'is'} no longer on the tree. The game changed since it was made.</span>` : ''}</div>
      ${list('Ascendancy', own.filter(i => this.d.nodes[i][7] && this.d.nodes[i][5] === 1))}${list('Keystones', pick(2))}${list('Notables', pick(1))}${this.quest.length ? `<h3 class="sec">From quests</h3><p class="dim">${this.quest.map(i => esc(this.text(i).name)).join(', ')}</p>` : ''}`;
  },
  mount() {
    const h = $('.tree[data-own]'); if (!h || !this.d) { this.h = null; this.big = false; return; }
    if (h !== this.h) {
      this.h = h; this.v = null; h.innerHTML = `<canvas tabindex="0" role="img"></canvas><div class="ttools"><input class="field" type="search" placeholder="Find a passive or stat" aria-label="Find a passive or stat" value="${esc(this.q)}"><span class="small dim" aria-live="polite"></span></div><div class="tzoom"><button aria-label="Zoom in">+</button><button aria-label="Zoom out">−</button><button class="w">Fit</button><button class="w">Full size</button></div><div class="ttip" hidden></div>`;
      const c = this.c = $('canvas', h), [plus, minus, fit, full] = h.querySelectorAll('.tzoom button'), at = e => { const r = c.getBoundingClientRect(); return [(e.clientX - r.left) * c.clientWidth / r.width, (e.clientY - r.top) * c.clientHeight / r.height]; };
      plus.onclick = () => this.zoom(1.5); minus.onclick = () => this.zoom(1 / 1.5); fit.onclick = () => { this.v = null; this.ask(); }; full.onclick = () => this.full(!this.big);
      $('input', h).oninput = e => { this.seek(e.target.value); this.ask(); }; $('input', h).onkeydown = e => { if (e.key === 'Enter' && this.hits?.length) this.find(this.hits[this.nth = ((this.nth ?? -1) + 1) % this.hits.length]); };
      c.addEventListener('wheel', e => { e.preventDefault(); this.zoom(Math.exp(-e.deltaY * (e.deltaMode ? .05 : .0016)), ...at(e)); }, { passive: false });
      c.onpointerdown = e => { c.setPointerCapture(e.pointerId); this.drag = at(e); c.classList.add('drag'); }; c.onpointerup = c.onpointercancel = () => { this.drag = null; c.classList.remove('drag'); };
      c.onpointermove = e => { const [x, y] = at(e); if (this.drag) { this.v.x -= (x - this.drag[0]) / this.v.s; this.v.y -= (y - this.drag[1]) / this.v.s; this.drag = [x, y]; this.hover(-1); this.ask(); } else this.hover(this.under(x, y), x, y); }; c.onpointerleave = () => this.hover(-1);
      c.onkeydown = e => { const m = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (m) { this.v.x += m[0] * 60 / this.v.s; this.v.y += m[1] * 60 / this.v.s; this.ask(); } else if (e.key === '+' || e.key === '=') this.zoom(1.3); else if (e.key === '-') this.zoom(1 / 1.3); else return; e.preventDefault(); };
      this.ro?.disconnect(); this.ro = new ResizeObserver(() => this.ask()); this.ro.observe(h);
    }
    this.c.setAttribute('aria-label', `Passive tree with ${this.on.size} passives taken. They are listed below.`); this.count(); this.ask();
  },
  full(on) { this.big = on; this.h.classList.toggle('whole', on); this.h.querySelectorAll('.tzoom button')[3].textContent = on ? 'Close' : 'Full size'; this.v = null; this.ask(); },
  seek(q) { this.q = q; this.nth = -1; q = q.trim().toLowerCase(); this.hits = q.length > 1 ? this.p.flatMap((p, i) => { if (!p || !p.r) return []; const t = this.text(i); return (t.name + '\n' + t.stats.join('\n')).toLowerCase().includes(q) ? [i] : []; }) : null; this.count(); },
  count() { const s = this.h && $('.ttools span', this.h); if (s) s.textContent = this.hits ? this.hits.length ? this.hits.length + ' found' : 'Nothing found' : ''; },
  find(i) { const p = this.p[i]; if (!p || !this.h) return; if (!this.big) this.h.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' }); this.v = { x: p.x, y: p.y, s: Math.max(this.v?.s || 0, .16) }; this.hover(i, this.c.clientWidth / 2, this.c.clientHeight / 2); this.ask(); },
  zoom(f, x = this.c.clientWidth / 2, y = this.c.clientHeight / 2) { const v = this.v, s = Math.min(.7, Math.max(.012, v.s * f)), W = this.c.clientWidth / 2, H_ = this.c.clientHeight / 2; v.x += (x - W) * (1 / v.s - 1 / s); v.y += (y - H_) * (1 / v.s - 1 / s); v.s = s; this.hover(-1); this.ask(); },
  fit() { const W = this.c.clientWidth, H_ = this.c.clientHeight, l = [...this.on.keys()].map(i => this.p[i]).filter(Boolean), all = l.length > 1 ? l : this.p.filter(Boolean), x = all.map(p => p.x), y = all.map(p => p.y), a = Math.min(...x), b = Math.max(...x), c = Math.min(...y), d = Math.max(...y); const s = Math.min(.3, W / (b - a + 1400), (H_ - 56) / (d - c + 1400)); this.v = { x: (a + b) / 2, y: (c + d) / 2 - 28 / s, s }; },
  under(x, y) { const v = this.v; if (!v) return -1; const X = (x - this.c.clientWidth / 2) / v.s + v.x, Y = (y - this.c.clientHeight / 2) / v.s + v.y; let best = -1, near = Infinity; this.p.forEach((p, i) => { if (!p || !p.r) return; const d = Math.hypot(p.x - X, p.y - Y) - p.r; if (d < 7 / v.s && d < near) { near = d; best = i; } }); return best; },
  hover(i, x, y) {
    const t = $('.ttip', this.h); if (i !== this.hov) { this.hov = i; this.ask(); } if (i < 0) { t.hidden = true; return; }
    const n = this.d.nodes[i], m = this.on.get(i), s = this.text(i), at = m && ['str', 'dex', 'int'].find(k => m[k]), what = ['', 'Notable', 'Keystone', '', '', '', '', 'Anoint only'][n[5]];
    t.innerHTML = `<b>${esc(n[5] === 6 && !n[7] ? this.cls + ' start' : s.name)}</b>${what || m && !m.start ? `<span class="small dim">${[what, m && !m.start && (this.tone(m) ? 'Taken, weapon set ' + this.tone(m)[1] : 'Taken')].filter(Boolean).join(' · ')}</span>` : ''}${s.stats.map(l => `<p>${esc(l)}</p>`).join('')}${at ? `<p>${{ str: 'Strength', dex: 'Dexterity', int: 'Intelligence' }[at]} picked here</p>` : ''}${m?.jewel ? `<p class="t-sell">${esc(m.jewel.name || m.jewel.base)}</p>${m.jewel.lines.slice(0, 8).map(l => `<p>${esc(l.t)}</p>`).join('')}` : ''}`;
    t.hidden = false; const W = this.c.clientWidth, H_ = this.c.clientHeight; t.style.left = Math.max(8, x + 18 + t.offsetWidth > W ? x - 14 - t.offsetWidth : x + 18) + 'px'; t.style.top = Math.max(8, Math.min(y + 14, H_ - t.offsetHeight - 8)) + 'px';
  },
  ask() { if (!this.soon) { this.soon = true; requestAnimationFrame(() => { this.soon = false; if (this.h?.isConnected && this.p) this.paint(); }); } },
  paint() {
    const c = this.c, w = c.clientWidth, h = c.clientHeight, dpr = devicePixelRatio || 1; if (!w || !h) return; if (!this.v) this.fit();
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
    const g = c.getContext('2d'), css = getComputedStyle(c), col = {}, v = this.v, s = v.s, px = 1 / s; for (const k of ['accent', 'text', 'dim', 'gold', 'w1', 'w2', 'panel']) { this.h.style.color = `var(--${k === 'w1' ? 'good' : k === 'w2' ? 'look' : k})`; col[k] = getComputedStyle(this.h).color; } this.h.style.color = '';
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, c.width, c.height); g.setTransform(dpr * s, 0, 0, dpr * s, dpr * (w / 2 - v.x * s), dpr * (h / 2 - v.y * s)); g.lineCap = 'round';
    const dimmed = this.hits ? .35 : 1;
    if (this.asc) { g.globalAlpha = .07; g.fillStyle = col.accent; g.beginPath(); g.arc(0, 0, 1180, 0, 6.2832); g.fill(); }
    g.strokeStyle = g.fillStyle = col.dim; g.globalAlpha = .3 * dimmed; g.lineWidth = Math.max(9, .7 * px); g.stroke(this.off); g.globalAlpha = .5 * dimmed; g.fill(this.nodes); g.lineWidth = Math.max(13, 1 * px); g.globalAlpha = .75 * dimmed; g.stroke(this.rings);
    g.globalAlpha = dimmed; g.lineWidth = Math.max(20, 2 * px); for (const [p, t] of this.lit) { g.strokeStyle = col[t || 'accent']; g.stroke(p); }
    for (const [i, m] of this.on) { const p = this.p[i]; if (!p) continue; const k = this.d.nodes[i][5], r = Math.max(p.r, (k === 1 || k === 2 || k === 3 || m.start ? 3.6 : 2) * px); g.beginPath(); this.dot(g, p, k, r); g.fillStyle = col[this.tone(m) || 'accent']; g.fill(); if (k === 1 || k === 2 || k === 3 || m.start) { g.strokeStyle = col.text; g.lineWidth = Math.max(9, 1 * px); g.stroke(); } }
    g.globalAlpha = 1; if (this.hits) for (const i of this.hits) { const p = this.p[i]; g.beginPath(); this.dot(g, p, this.d.nodes[i][5], Math.max(p.r, 3.4 * px)); g.fillStyle = col.gold; g.fill(); }
    if (this.hov >= 0) { const p = this.p[this.hov]; g.beginPath(); g.arc(p.x, p.y, Math.max(p.r, 4 * px) + 5 * px, 0, 6.2832); g.strokeStyle = col.text; g.lineWidth = 2 * px; g.stroke(); }
    if (s > .1) { g.fillStyle = col.dim; g.textAlign = 'center'; g.textBaseline = 'middle'; g.font = `600 ${11.5 * px}px "Segoe UI",sans-serif`; const X = w / 2 * px + 300, Y = h / 2 * px + 300; this.d.nodes.forEach((n, i) => { const p = this.p[i]; if (p && n[5] === 4 && Math.abs(p.x - v.x) < X && Math.abs(p.y - v.y) < Y) g.fillText(n[2].replace(/ Mastery$/, ''), p.x, p.y); }); }
  },
};
document.addEventListener('keydown', e => { if (e.key === 'Escape' && Tree.big && Tree.h) Tree.full(false); });
