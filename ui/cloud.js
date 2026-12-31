/* Your account, two-step sign-in, friends and their sales. Talks straight to Supabase; the database itself decides
   who may see what (cloud/setup.sql). Only the publishable key is in here, which is meant to be public. */
const CLOUD = { url: '__CLOUD_URL__', key: '__CLOUD_KEY__' };
const cloud = {
  s: null, me: null, step: '', email: '', factor: '', enrol: null, busy: '', err: '', info: '', reset: false,
  people: [], sales: [], loaded: 0, who: 'all', offline: '',

  // "Keep me signed in" off: the session is only remembered until Sin Tax closes. While a password is being reset it isn't remembered at all.
  get stay() { return localStorage.getItem('sintax.stay') !== '0'; }, set stay(v) { localStorage.setItem('sintax.stay', v ? '1' : '0'); if (this.s) this.save(); },
  load() { try { this.s = JSON.parse(sessionStorage.getItem('sintax.session') || localStorage.getItem('sintax.session') || 'null'); } catch (e) { this.s = null; } },
  save() { for (const [box, on] of [[localStorage, this.stay], [sessionStorage, !this.stay]]) if (this.s && on && !this.reset) box.setItem('sintax.session', JSON.stringify(this.s)); else box.removeItem('sintax.session'); },
  keep(t) {
    this.s = t ? { at: t.access_token, rt: t.refresh_token, exp: Date.now() + (t.expires_in || 3600) * 1000, uid: t.user?.id || this.s?.uid, email: t.user?.email || this.s?.email } : null;
    this.save();
  },
  get aal() { try { return JSON.parse(atob(this.s.at.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).aal || 'aal1'; } catch (e) { return 'aal1'; } },

  words(d, code) {
    const m = String(d?.msg || d?.message || d?.error_description || d?.error || ''), c = String(d?.error_code || d?.code || '');
    if (c === 'invalid_credentials' || /invalid login/i.test(m)) return 'That email and password don’t match.';
    if (c === 'user_already_exists' || /already registered/i.test(m)) return 'There is already an account with that email. Sign in instead.';
    if (c === 'email_not_confirmed') return 'Confirm your email first: open the link Supabase sent you.';
    if (c === 'weak_password') return 'Pick a stronger password: 10 characters or more.';
    if (c === 'same_password') return 'That is the password you already have. Pick a new one.';
    if (c === 'otp_expired') return 'That code is wrong or too old. Check the newest email, or send another.';
    if (c === 'email_address_not_authorized' || /error sending/i.test(m)) return 'Reset emails aren’t set up yet, so this can’t be sent.';
    if (c === 'over_email_send_rate_limit' || /security purposes/i.test(m)) return 'An email was just sent. Wait a minute before asking for another.';
    if (c === 'mfa_verification_failed' || /totp/i.test(m)) return 'That code isn’t right. Codes change every 30 seconds, so try the newest one.';
    if (/database error saving/i.test(m)) return 'That name was just taken, or the database setup hasn’t been run yet.';
    if (code === 404 || c === 'PGRST202' || c === 'PGRST205' || c === '42P01') return 'The friends database isn’t set up yet.';
    if (c === '42501') return 'That isn’t allowed right now.';
    if (c === '23514') return 'Something in there is too long or not allowed.';
    if (code === 429) return 'Too many tries. Wait a few minutes.';
    return m || 'That didn’t work (' + code + ').';
  },
  async call(path, method = 'GET', body, extra = {}) {
    if (this.s && extra.auth !== false && this.s.exp - Date.now() < 60000) await this.refresh();
    let r;
    try {
      r = await fetch(CLOUD.url + path, { method, body: body === undefined ? undefined : JSON.stringify(body),
        headers: { apikey: CLOUD.key, ...(this.s && extra.auth !== false ? { Authorization: 'Bearer ' + this.s.at } : {}), 'Content-Type': 'application/json', ...(extra.headers || {}) } });
    } catch (e) { throw Object.assign(Error('Can’t reach the friends server. Check your internet.'), { net: true }); }
    const t = await r.text(); let d = null; try { d = t ? JSON.parse(t) : null; } catch (e) { }
    if (!r.ok) throw Object.assign(Error(this.words(d, r.status)), { code: r.status, id: d?.error_code || d?.code });
    return d;
  },
  refreshing: null,
  refresh() {       // one at a time: a refresh token only works once
    return this.refreshing ||= (async () => {
      try { this.keep(await this.call('/auth/v1/token?grant_type=refresh_token', 'POST', { refresh_token: this.s.rt }, { auth: false })); }
      catch (e) { if (!e.net && e.code !== 429 && !(e.code >= 500)) { this.forget(); throw Error('You were signed out. Sign in again.'); } throw e; }
      finally { this.refreshing = null; }
    })();
  },
  rpc(name, args = {}) { return this.call('/rest/v1/rpc/' + name, 'POST', args); },
  forget() { this.reset = false; this.keep(null); Object.assign(this, { me: null, people: [], sales: [], loaded: 0, step: '', enrol: null, who: 'all', factor: '' }); Object.assign(H, { view: 'feed', posts: null, notes: null, chat: null, box: [], talk: null, guild: null, guilds: null, guildAt: 0, prof: null, reports: null, board_: null, n: {}, open: {}, pic: null, item: null, att: null, err: '' }); B.shared = null; levelSent = ''; if (B.tab === 'shared') B.on = null; },

  // run something with the button showing it is busy
  async run(name, fn) {
    if (this.busy) return;
    this.busy = name; this.err = this.info = ''; draw();
    try { await fn.call(this); } catch (e) { this.err = e.message; }
    this.busy = ''; draw();
  },
  signUp(email, password, name) {
    return this.run('up', async () => {
      if (!/^[A-Za-z0-9_\-]{3,20}$/.test(name)) throw Error('Pick a name of 3 to 20 letters, numbers, - or _. Friends see this name, never your email.');
      if (password.length < 10) throw Error('Use a password of 10 characters or more.');
      if (await this.call('/rest/v1/rpc/name_free', 'POST', { wanted: name }, { auth: false }) === false) throw Error('That name is taken.');
      const t = await this.call('/auth/v1/signup', 'POST', { email, password, data: { name } }, { auth: false });
      if (!t.access_token) { this.step = 'in'; this.email = email; this.info = 'Almost there. Open the link in the email you just got, then sign in here.'; return; }
      this.keep(t); await this.enter(true);
    });
  },
  signIn(email, password) {
    return this.run('in', async () => {
      const t = await this.call('/auth/v1/token?grant_type=password', 'POST', { email, password }, { auth: false });
      const f = (t.user?.factors || []).find(f => f.status === 'verified' && f.factor_type === 'totp');
      this.keep(t);
      if (f) { this.factor = f.id; this.step = 'code'; return; }
      await this.enter(true);
    });
  },
  async prove(factor, code) {
    const c = await this.call(`/auth/v1/factors/${factor}/challenge`, 'POST', {});
    this.keep(await this.call(`/auth/v1/factors/${factor}/verify`, 'POST', { challenge_id: c.id, code: code.replace(/\D/g, '') }));
  },
  code(code) { return this.run('code', async () => { await this.prove(this.factor, code); if (this.reset) { this.step = 'newpass'; return; } await this.enter(); }); },
  // Forgot password: a code by email, then the authenticator code if that is on, then a new password.
  forgot(email) { return this.run('mail', async () => { await this.call('/auth/v1/recover', 'POST', { email }, { auth: false }); this.email = email; this.step = 'mail'; this.info = 'Sent. If that email has an account, the code arrives in a minute or two. Check spam too.'; }); },
  mailed(code) {
    return this.run('mail', async () => {
      const t = await this.call('/auth/v1/verify', 'POST', { type: 'recovery', email: this.email, token: code.replace(/\D/g, '') }, { auth: false });
      this.reset = true; this.keep(t); this.step = 'newpass';
      const u = await this.call('/auth/v1/user'), f = (u.factors || []).find(f => f.status === 'verified' && f.factor_type === 'totp'); if (f) { this.factor = f.id; this.step = 'code'; }
    });
  },
  newpass(p) {
    return this.run('pass', async () => {
      if (p.length < 10) throw Error('Use a password of 10 characters or more.');
      await this.call('/auth/v1/user', 'PUT', { password: p }); this.reset = false; this.save();
      try { await this.call('/auth/v1/logout?scope=others', 'POST', {}); } catch (e) { }      // whoever else was signed in isn't any more
      await this.enter(true); toast('New password saved');
    });
  },
  // fresh: they just typed their password, so it is a good moment to offer the authenticator
  async enter(fresh) {
    const u = await this.call('/auth/v1/user'); const f = (u.factors || []).find(f => f.status === 'verified' && f.factor_type === 'totp');
    this.factor = f ? f.id : ''; this.s.email = u.email; this.s.uid = u.id; this.save();
    if (f && this.aal !== 'aal2') { this.step = 'code'; return; }
    if (!f && fresh && !localStorage.getItem('sintax.no2fa.' + u.id)) try { await this.enrolNew(u); this.step = 'protect'; return; } catch (e) { this.enrol = null; }
    await this.self(); this.step = ''; await this.pull(); push(); pulse(); levelCheck(); load();
  },
  async self() { const [p] = await this.call('/rest/v1/profiles?select=id,name,picture,role,guild&id=eq.' + this.s.uid); if (!p) throw Error('Your profile is missing. The database may not be set up yet.'); this.me = p; },
  signOut() { return this.run('out', async () => { try { await this.call('/auth/v1/logout?scope=local', 'POST', {}); } catch (e) { } this.forget(); }); },
  password(p) { return this.run('pass', async () => { if (p.length < 10) throw Error('Use a password of 10 characters or more.'); await this.call('/auth/v1/user', 'PUT', { password: p }); this.step = ''; toast('Password changed'); }); },
  twoStart() { return this.run('two', async () => this.enrolNew(await this.call('/auth/v1/user'))); },
  async enrolNew(u) {
    for (const f of u.factors || []) if (f.status !== 'verified') await this.call('/auth/v1/factors/' + f.id, 'DELETE');      // one that was never finished
    const f = await this.call('/auth/v1/factors', 'POST', { factor_type: 'totp', friendly_name: 'Sin Tax ' + Date.now().toString(36), issuer: 'Sin Tax' });
    const q = f.totp.qr_code; this.enrol = { id: f.id, secret: f.totp.secret, qr: q.startsWith('data:') ? q : 'data:image/svg+xml;utf-8,' + encodeURIComponent(q) };
  },
  skipTwo() { localStorage.setItem('sintax.no2fa.' + this.s.uid, '1'); this.enrol = null; return this.run('in', this.enter); },
  twoFinish(code) { return this.run('two', async () => { await this.prove(this.enrol.id, code); this.factor = this.enrol.id; this.enrol = null; if (this.step === 'protect') await this.enter(); toast('Two-step sign-in is on'); }); },
  twoOff() { return this.run('two', async () => { await this.call('/auth/v1/factors/' + this.factor, 'DELETE'); this.factor = ''; await this.refresh(); toast('Two-step sign-in is off'); }); },
  leave() { return this.run('leave', async () => { for (;;) { const l = await this.call('/storage/v1/object/list/media', 'POST', { prefix: this.s.uid, limit: 100 }); if (!l?.length) break; await this.call('/storage/v1/object/media', 'DELETE', { prefixes: l.map(f => this.s.uid + '/' + f.name) }); if (l.length < 100) break; }
    await this.rpc('delete_my_account'); localStorage.removeItem('sintax.pushed.' + this.s.uid); this.forget(); toast('Your account and shared sales are deleted'); }); },

  async pull() {
    const id = this.s.uid, rows = await this.call('/rest/v1/friendships?select=id,requester,addressee,status'), other = r => r.requester === id ? r.addressee : r.requester;
    const names = {}; if (rows.length) for (const p of await this.call(`/rest/v1/profiles?select=${WHO}&id=in.(` + rows.map(other).join(',') + ')')) names[p.id] = p;
    this.people = rows.map(r => ({ name: 'Someone', ...names[other(r)], fid: r.id, id: other(r), state: r.status === 'accepted' ? 'friend' : r.requester === id ? 'asked' : 'asks' })).sort((a, b) => a.name.localeCompare(b.name));
    this.sales = this.people.some(p => p.state === 'friend') ? await this.call(`/rest/v1/sales?select=user_id,key,title,price,divine,sold_at,league,lucky&user_id=neq.${id}&order=sold_at.desc&limit=500`) : [];
    this.loaded = Date.now(); this.offline = '';
    if (this.who !== 'all' && !this.people.some(p => p.id === this.who && p.state === 'friend')) this.who = 'all';
  },
  async poll() {
    if (!this.me || this.busy) return;
    try { await this.pull(); } catch (e) { this.offline = e.message; }
    draw();
  },
  add(name) {
    return this.run('add', async () => {
      const r = await this.rpc('add_friend', { friend_name: name.trim() });
      if (r !== 'asked' && r !== 'friends') throw Error({ nobody: 'Nobody has that name. Check the spelling.', self: 'That is you.', already: 'You already asked, or are already friends.', full: 'You have too many open requests.' }[r] || 'That didn’t work.');
      this.info = r === 'friends' ? 'You are friends now.' : 'Asked. Their sales show up once they accept.'; await this.pull();
    });
  },
  accept(fid) { return this.run('fr' + fid, async () => { await this.rpc('accept_friend', { friendship: fid }); await this.pull(); pulse(); }); },
  drop(fid) { return this.run('fr' + fid, async () => { await this.call('/rest/v1/friendships?id=eq.' + fid, 'DELETE'); await this.pull(); pulse(); }); },

  // Keep your shared copy the same as the Sales tab. Only ever removes rows that this PC shared itself.
  async share(rows, on, league) {
    if (!this.me) return;
    const k = 'sintax.pushed.' + this.s.uid; let had; try { had = JSON.parse(localStorage.getItem(k) || '{}'); } catch (e) { had = {}; }
    const want = {}; if (on) for (const r of rows.slice(0, 2000)) want[r.key] = r.lucky ? 1 : 0;
    const up = rows.filter(r => r.key in want && had[r.key] !== want[r.key]), gone = Object.keys(had).filter(x => !(x in want));
    for (let i = 0; i < up.length; i += 200) {
      const part = up.slice(i, i + 200);
      await this.call('/rest/v1/sales?on_conflict=user_id,key', 'POST', part.map(r => ({ user_id: this.s.uid, key: r.key, title: r.title.slice(0, 120), price: r.text.slice(0, 40), divine: r.div, sold_at: new Date(r.sold * 1000).toISOString(), league: league.slice(0, 60), lucky: r.lucky })),
        { headers: { Prefer: 'resolution=merge-duplicates,return=minimal' } });
      for (const r of part) had[r.key] = want[r.key];
      localStorage.setItem(k, JSON.stringify(had));
    }
    for (let i = 0; i < gone.length; i += 80) {
      const part = gone.slice(i, i + 80);
      await this.call(`/rest/v1/sales?user_id=eq.${this.s.uid}&key=in.(${part.join(',')})`, 'DELETE');
      for (const x of part) delete had[x];
      localStorage.setItem(k, JSON.stringify(had));
    }
  },
};
let pushing = 0, pushAgain = false, pushedFor = '';
async function push() {         // called whenever the sales, or the share switch, may have changed
  if (!S || !cloud.me) return;
  const sig = cloud.s.uid + S.conf.share + S.sales.rows.map(r => r.key + r.lucky).join();
  if (sig === pushedFor) return;
  if (pushing) { pushAgain = true; return; }
  pushing = 1;
  try { await cloud.share(S.sales.rows, S.conf.share, S.conf.league); pushedFor = sig; cloud.offline = ''; } catch (e) { cloud.offline = e.message; }
  pushing = 0; if (pushAgain) { pushAgain = false; push(); }
}
