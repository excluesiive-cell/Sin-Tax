"""Sin Tax's engine behind the page: a small local server that only the app itself can reach (it knows the key).
/state waits until something changed, so the page is always up to date without asking all the time."""
import hashlib, hmac, http.server, json, os, sys, threading, time, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brain, builds, craft, deals, engine as E, lookup, plan, watch
from core import Core, wording

KEY = os.environ.get('SINTAX_KEY') or os.urandom(16).hex()
SIDES = (('prefix', 'Prefixes'), ('suffix', 'Suffixes'), ('unique', 'Unique stats'), ('other', 'Stats'), ('corruption', 'From corruption'),
         ('implicit', 'Built in'), ('enchant', 'Enchant'), ('rune', 'From runes'), ('skill', 'Skills'))
LOCKED = {'Corrupted', 'Twice Corrupted', 'Mirrored', 'Sanctified', 'Unmodifiable'}
SCAN = {'unique': 'uniques', 'gear': 'rare gear', 'jewel': 'jewels', 'map': 'maps', 'tablet': 'tablets'}
app = Core()


def money(v): return app.market.price(v) if app.market.when else '%s Divine' % format(v, ',.2f')


def chrome(waiting=False):
    """Why live prices can't come in right now, and what to do; '' when they can."""
    now = time.time()
    if not app.server: return 'Another Sin Tax is open and is using the Chrome add-on. Close that one and this one takes over by itself.'
    if not app.looker.stuck(now, app.born): return ''
    if now - app.linked < 180: return 'Chrome is running an old copy of the Sin Tax add-on. In Chrome, open chrome://extensions and press the round arrow on "PoE2 Trade History + Sin Tax". Once is enough.'
    return "Chrome is not answering, so I can't see live prices. Open Chrome with the Sin Tax add-on turned on." + (' This item is in line and starts by itself.' if waiting else '')


def tone(res): return {'sell': 'sell', 'bargain': 'low', 'listed': 'listed', 'no': 'bad', 'look': 'look', 'stack': 'info'}.get(res['verdict'], 'info')


def row(it):
    res = app.judge(it); t = it.get('track')
    return {'id': it['id'], 'title': app.title(it), 'cls': it['class'], 'rarity': it['rarity'], 'short': wording(res['title'])[2] if res else '…', 'tone': tone(res) if res else 'dim',
            'listed': bool(t), 'due': bool(t and res and res.get('new')), 'craft': bool(it.get('craft'))}


def rivals(it):
    """What others ask for the same thing right now."""
    now, look = time.time(), it.get('look'); r = app.market.when and look and lookup.read(look, it, app.market)
    cut = app.looker.stuck(now, app.born) or not app.server; line = app.looker.busy(it); busy = line and not cut
    out = {'busy': busy, 'rows': [], 'msg': '', 'checked': None}
    if look:
        s = r['step'] if r else look['steps'][-1]
        out.update(checked=E.ago((now - look['when']) / 3600), total='None' if not r else '10,000+' if s['total'] >= 10000 else format(s['total'], ','), link=True,
                   on='With %s.' % ', '.join(s['on']) if s['on'] else 'Same name, any rolls.' if it['rarity'] == 'Unique' else 'Same kind of item.', missed=', '.join(s['missed'] or []))
        for v, w in r['got'] if r else ():
            name = lookup.CODES.get(w['cur'], w['cur'].replace('-', ' ').title()); old = w['at'] and now - w['at']
            out['rows'].append({'price': '%s %s' % (format(w['amount'], ',.10g'), name[:-4] if name.endswith(' Orb') else name), 'age': E.ago(max(0, old) / 3600) if old else '', 'stale': bool(old and old > lookup.STALE)})
    hold = app.looker.eta(it, now)[1] if busy else 0; long = busy and lookup.paused(app.looker.pace, now)
    out['msg'] = chrome(line) if cut else long or ('Checking what others ask, about %d min' % round(hold / 60) if hold > 90 else 'Checking what others ask, about %d sec' % (round(hold / 5) * 5) if hold > 7 else
                 'Checking what others ask' if busy else it.get('look_error') or ('' if look else 'Not checked yet.'))
    return out


def stats(it):
    mods, room, st = brain.details(it), brain.room(it), brain.states(it); locked = bool(set(st) & LOCKED); kinds = {g['kind'] for g in mods}; out = []
    for side, name in SIDES:
        g = [m for m in mods if m['side'] == side]
        if not g and (not (room and side in ('prefix', 'suffix')) or it['unid'] or any(m['side'] == 'other' for m in mods)): continue
        left = room - len(g) if room and side in ('prefix', 'suffix') else None
        out.append({'name': name, 'count': None if left is None else '%d of %d' % (len(g), room) + (', %d open' % left if left > 0 and not locked else ''),
                    'mods': [{'kind': m['kind'] if m['kind'] in ('fractured', 'desecrated', 'crafted') else '', 'tier': m['tier'], 'name': m['name'], 'lines': m['lines']} for m in g]})
    tags = [{'t': s, 'tone': 'bad' if 'orrupted' in s else 'look'} for s in st] + [{'t': k.capitalize(), 'tone': c} for k, c in (('fractured', 'sell'), ('desecrated', 'low'), ('crafted', 'listed')) if k in kinds]
    if it['quality']: tags.append({'t': 'Quality %d%%' % it['quality'], 'tone': ''})
    if it['sockets']: tags.append({'t': '%d socket%s' % (it['sockets'], '' if it['sockets'] == 1 else 's'), 'tone': ''})
    if it['ilvl']: tags.append({'t': 'Item level %d' % it['ilvl'], 'tone': ''})
    return {'tags': tags, 'groups': out if mods else []}


def card(it):
    """Everything about the picked item."""
    res = app.judge(it); d = {**row(it), 'sub': it['class'] if it['rarity'] == 'Currency' else (it['rarity'] + ' ' + it['class']).strip(), 'ready': bool(res)}
    if 'stats' not in it: it['stats'] = stats(it)
    d['stats'] = it['stats']
    if not res: return d
    small, big, _ = wording(res['title']); tip = app.try_craft(it); t = it.get('track'); g = app.crafting(it)
    if res.get('risky'): small = 'Could be worth a lot, start at'
    if tip and tip[0] and res['title'] == 'BREAK DOWN': small, big, d['tone'] = 'Not worth selling as it is', 'Try crafting it', 'listed'
    h = plan.hint(res, it, app.market)
    d.update(small=small, big=big, why=res['why'], tip={'yes': bool(tip[0]), 't': tip[1]} if tip else None, hint={'dir': h[0], 't': h[1], 'sub': h[2]} if h else None,
             track=app.can_track(it), want=app.suggested(it), modes=bool(res.get('max') and not t), mode=it.get('mode') or '', ask=t and t['text'], since=t and E.ago((time.time() - t['listed']) / 3600),
             find=res['verdict'] == E.LOOK and not it['unid'] and it['rarity'] != 'Rare', rivals=rivals(it) if app.can_look(it) else None,
             guide=g and {**{k: g[k] for k in ('title', 'kind', 'lines', 'note', 'steps')}, 'cost': app.market.price(g['cost']) if g['cost'] else '', 'waiting': bool(it.get('waiting'))},
             spent=app.market.price(it['craft']['spent']) if it.get('craft') else '')
    return d


def deal_key(d): return hashlib.sha256(repr(deals.mark(d)).encode()).hexdigest()[:20]


def deal_list():
    f, now, out = app.finder, time.time(), []
    for d in f.shown():
        been = f.been(d); note = []
        if d.get('sold'): note.append('about %d of this base sold a day' % d['sold'])
        if (d.get('users') or 0) > 1: note.append('used by %d classes' % d['users'])
        if d.get('on'): note.append('compared by ' + ', '.join(d['on']))
        if d['age'] is not None: note.append('listed %s ago' % E.ago(max(0, d['age']) / 3600))
        out.append({'key': deal_key(d), 'name': d['name'], 'sub': d['sub'], 'buy': d['text'], 'sell': app.market.price(d['sell'], True), 'gain': app.market.price(d['gain'], True), 'odd': bool(d['odd']),
                    'been': E.ago(max(0, now - been) / 3600) if been else '', 'note': note, 'seen': E.ago((now - d['when']) / 3600)})
    s, off = f.scanning(), chrome()
    line = (off if f.on else '') or (f.error if out else '') or (('Scanning new ' + (s[1] or SCAN[s[0]]) if s else 'Checking %d of %d' % (f.of - len(f.todo), f.of)) if f.on else '')
    return {'on': f.on, 'line': line, 'busy': bool(f.on and not off), 'list': out, 'done': f.of - len(f.todo) if f.on and not s else 0, 'of': f.of if f.on and not s else 0,
            'empty': off or f.error or ('Nothing yet. The best ones show up as I find them.' if f.on else 'No deals this time. Press it again to check the next ones.' if f.ran else ''),
            'demand': bool(app.demand.ready(app.conf['league']) and app.demand.bases)}


def key_of(s): return hashlib.sha256(('%s|%s|%s|%d' % (s.get('id') or '', s['title'], s.get('text'), s['sold'])).encode()).hexdigest()[:24]


def sale_list():
    out = []
    for s in app.sales[::-1]:
        c = s.get('craft'); v = s['ask'] - c['start'] - c['spent'] if isinstance(c, dict) else None
        out.append({'key': key_of(s), 'title': s['title'], 'text': s.get('text') or money(s['ask']), 'div': round(s['ask'], 6), 'sold': s['sold'], 'rough': bool(s.get('rough')), 'took': E.ago((s['sold'] - s['listed']) / 3600) if s.get('listed') else '',
                    'made': None if v is None else ('' if v >= 0 else '-') + money(abs(v)), 'lucky': bool(s.get('lucky')), 'undo': bool(s.get('item'))})
    took = sorted((s['sold'] - s['listed']) / 3600 for s in app.sales if s.get('listed')); made, sold, open_ = app.craft_sums(); n = len(took)
    mid = (took[n // 2] if n % 2 else (took[n // 2 - 1] + took[n // 2]) / 2) if took else 0
    week = sum(s['ask'] for s in app.sales if time.time() - s['sold'] < 7 * 86400)
    return {'rows': out, 'note': app.sales_note(), 'earned': money(sum(s['ask'] for s in app.sales)) if app.sales else '0', 'week': money(week) if week else '0', 'count': len(app.sales), 'usual': E.ago(mid) if took else '',
            'craft': ('' if made >= 0 else '-') + money(abs(made)) if sold or app.wasted else '', 'open': money(open_) if open_ else '', 'left': max(0, E.LEARN - app.timed), 'nudge': app.nudge}


def state():
    m = app.market; text, col = app.status(); line, button, st = app.account(); sums = {}
    if m.when:
        all_ = [r for r in map(app.judge, app.items) if r]
        a = sum(r['ask'] or 0 for r in all_ if r['verdict'] in (E.SELL, E.BARGAIN)); b = sum(r['ask'] or 0 for r in all_ if r['verdict'] == E.LISTED)
        sums = {'sell': m.price(a) if a else '', 'shop': m.price(b) if b else '', 'due': len(app.due())}
    return {'v': app.version, 'ready': bool(m.when), 'status': {'t': text, 'tone': {'sell': 'good', 'look': 'look', 'no': 'bad'}[col]}, 'flash': app.flash[0], 'conf': app.conf, 'account': {'t': line, 'button': button, 'state': st}, 'chrome': chrome(),
            'items': [row(i) for i in app.items], 'sums': sums, 'sel': card(app.sel) if app.sel else None, 'scans': app.scans, 'tally': app.tally, 'solds': app.sold_now, 'deals': deal_list(), 'sales': sale_list(), 'unseen': app.unseen(),
            'watching': len(app.watching), 'rates': {'chaos': round(m.rates['chaos'], 4), 'exalted': round(m.rates['exalted'], 4)} if m.when else None,
            'brought': app.brought, 'first': app.first and not app.items and not app.sales, 'options': {'button': list(app.BUTTONS), 'kinds': deals.KINDS, 'money': deals.MONEY, 'groups': list(E.GROUPS) + ['Watching']}}


def good(x):
    w = app.watching.get(watch.key(x)); n = w and w.get('news')
    return {'name': x['name'], 'sub': x['sub'], 'price': app.market.price(x['price']), 'trend': round(x['trend'], 1), 'note': x['note'], 'star': None if watch.key(x) == watch.MONEY else bool(w), 'key': str(watch.key(x)),
            'link': E.market_link(x, app.conf['league']), 'news': n and {'pct': round(n['pct'] * 100), 'when': n['when']}}


def market(d):
    if not app.market.when: return {'list': [], 'total': 0}
    group = d.get('group') or 'Everything'; mine = group == 'Watching'; hits = E.search(app.catalog, str(d.get('q') or '')[:80], 'Everything' if mine else group)
    if mine:
        hits = [x for x in hits if watch.key(x) in app.watching]
        if app.unseen(): app.seen(); app.changed()
    return {'total': len(hits), 'list': [good(x) for x in hits[:min(600, int(d.get('n') or 60))]]}


def exchange(d):
    if not app.market.when: return {}
    n, it = E.amount(str(d.get('text') or '')[:80], app.catalog); r = app.market.rates; show = lambda v: format(v, ',.0f') if v >= 100 else format(v, ',.1f') if v >= 10 else format(v, ',.2f') if v >= .01 or not v else 'under 0.01'
    out = {'what': '%s × %s' % (format(n, ',.10g'), it['name']) if it else '', 'values': [{'cur': c, 'v': show(n * it['price'] * k) if it else '–'} for c, k in (('Divine', 1), ('Chaos', r['chaos']), ('Exalted', r['exalted']))]}
    out['up'], out['down'] = ([{'name': x['name'], 'price': app.market.price(x['price']), 'trend': round(x['trend'], 1)} for x in l[:10]] for l in E.movers(app.catalog))
    return out


def uniques(): return {x['name'].lower(): x for x in app.catalog if x.get('group') == 'Uniques'} if app.market.when else {}


def tree(d):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tree.json'), encoding='utf-8') as f: return json.load(f)


def show_build(b, u):
    """A build with today's price on every unique in it."""
    total, out = 0, []
    for i in b['items']:
        x = u.get(i['name'].lower()) if i['rarity'] == 'unique' else None
        if x: total += x['price']
        out.append({**i, 'price': app.market.price(x['price']) if x else '', 'q': x['name'] if x else ''})
    return {**b, 'old': builds.old(b), 'items': out, 'cost': app.market.price(total) if total else ''}


def build(d):
    lib, u, act = app.library, uniques(), d.get('act')
    try:
        if act == 'add': b = lib.add(str(d.get('text') or '')[:builds.MOST], set(u), str(d.get('title') or ''), str(d.get('link') or '')); return {'ok': True, 'build': show_build(b, u), 'groups': lib.groups(set(u))}
        if act == 'read': return {'ok': True, 'build': lib.read(str(d.get('text') or '')[:builds.MOST], set(u), '', str(d.get('link') or ''))}
        if act == 'price': return {'ok': True, 'build': show_build(builds.sound(d.get('data')), u)}
        if act == 'game': d['key'] = lib.to_game(str(d.get('name') or ''), str(d.get('text') or '')[:builds.MOST])
        if act == 'drop': lib.drop(d.get('key'))
        b = lib.find(d.get('key'), set(u)) if d.get('key') and act != 'drop' else None
        return {'ok': True, 'build': show_build(b, u) if b else None, 'groups': lib.groups(set(u))}
    except builds.Bad as e: return {'ok': False, 'error': str(e)}
    except OSError: return {'ok': False, 'error': 'Windows did not let me save that file.'}


def do(d):
    """Something was pressed."""
    act, it = d.get('act'), app.find_item(d.get('id')); text = str(d['text'])[:80] if d.get('text') is not None else None; ok = {'ok': True}; price = {'ok': False, 'error': 'Type a price with its currency, like 5 Chaos.'}
    if act in ('select', 'list', 'sold', 'discard', 'mode', 'look', 'use', 'unuse', 'result', 'find'):
        if not it: return {'ok': False, 'error': 'That item is not on the list any more.'}
        if act == 'select': app.select(it)
        elif act == 'list': return ok if app.list_it(it, text) else price
        elif act == 'sold': return ok if app.sold(it, text) else price
        elif act == 'discard': app.discard(it)
        elif act == 'mode': app.set_mode(it, d.get('mode') if d.get('mode') in plan.MODES else None)
        elif act == 'look': app.look_up(it)
        elif act == 'use': app.use(it)
        elif act == 'unuse': app.unuse(it)
        elif act == 'find': return {'ok': True, 'open': E.item_link(it, app.conf['league'])}
        elif act == 'result':
            look = it.get('look'); r = look and app.market.when and lookup.read(look, it, app.market)
            if look: return {'ok': True, 'open': E.result_link((r['step'] if r else look['steps'][-1])['query'], look['league'])}
        return ok
    if act == 'clear': app.clear()
    elif act in ('undo_sale', 'lucky'):
        s = next((s for s in app.sales if key_of(s) == d.get('key')), None)
        if not s: return {'ok': False, 'error': 'That sale is not on the list any more.'}
        (app.undo_sale if act == 'undo_sale' else app.toggle_lucky)(s)
    elif act == 'star':
        x = next((x for x in app.catalog if str(watch.key(x)) == d.get('key')), None)
        if x: app.toggle_watch(x)
    elif act == 'hunt':
        if app.finder.on: app.finder.stop(); app.changed()
        elif not app.find_deals(text or ''): return {'ok': False, 'error': 'Type a budget with its currency, like 5 Divine.' if app.market.when else 'Prices are still loading.'}
    elif act == 'deal':
        x = next((x for x in app.finder.shown() if deal_key(x) == d.get('key')), None)
        if x: app.open_deal(x)
    elif act == 'deal_pick' and d.get('key') in ('deal_kind', 'deal_cur') and d.get('value') in (deals.KINDS if d['key'] == 'deal_kind' else deals.MONEY): app.pick_deal(d['key'], d['value'])
    elif act == 'sign_in': app.sign_in()
    elif act == 'trade_site': app.trade_site()
    elif act == 'conf':
        k, v = d.get('key'), d.get('value')
        if k == 'league' and isinstance(v, str) and v.strip(): app.configure(v.strip()[:60], app.conf['min_chaos'])
        elif k == 'min_chaos':
            try: v = float(str(v).replace(',', '.'))
            except ValueError: return {'ok': False, 'error': 'Type a number.'}
            if not 0 <= v < 1e9: return {'ok': False, 'error': 'Type a number.'}
            app.configure(app.conf['league'], v)
        elif k == 'button' and v in app.BUTTONS or k in ('theme', 'look') and isinstance(v, str) and len(v) < 20 or k in ('motion', 'overlay', 'share') and isinstance(v, bool) or k == 'alpha' and type(v) is int and 50 <= v <= 100:
            app.conf[k] = v; app.store(); app.changed()
        else: return {'ok': False}
    elif act == 'import': return app.import_from(str(d.get('dir') or ''))
    else: return {'ok': False}
    return ok


class H(http.server.BaseHTTPRequestHandler):
    protocol_version, timeout = 'HTTP/1.1', 60
    def log_message(self, *a): pass
    def reply(self, code, d):
        b = json.dumps(d, separators=(',', ':')).encode(); self.send_response(code)
        for k, v in (('Content-Type', 'application/json'), ('Cache-Control', 'no-store'), ('Content-Length', str(len(b)))): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def ours(self): return hmac.compare_digest((self.headers.get('X-Sin-Tax-Key') or '').encode(), KEY.encode())
    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
            if not self.ours() or not 0 <= n <= 900_000: self.close_connection = True; return self.reply(403, {})
            d = json.loads(self.rfile.read(n) or b'{}')
            if not isinstance(d, dict): return self.reply(400, {})
            if self.path == '/state':
                with app.news_flag:
                    if d.get('v') == app.version: app.news_flag.wait_for(lambda: app.version != d.get('v'), 25)
                    out = state()
            else:
                fn = {'/market': market, '/exchange': exchange, '/builds': build, '/tree': tree, '/do': do}.get(self.path)
                if not fn: return self.reply(404, {})
                with app.lock: out = fn(d)
            self.reply(200, out)
        except (OSError, ValueError): self.close_connection = True
        except Exception: traceback.print_exc(); self.close_connection = True; self.reply(500, {'ok': False, 'error': 'Something went wrong in the pricing part.'})


def main():
    class Server(http.server.ThreadingHTTPServer): daemon_threads = True
    s = Server(('127.0.0.1', 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
    stop = threading.Event()
    threading.Thread(target=lambda: (sys.stdin.buffer.read(), stop.set()), daemon=True).start()      # the app closed
    print('PORT %d' % s.server_port, flush=True); last = ''
    while not stop.is_set():
        try:
            with app.lock: app.tick()
        except Exception:
            e = traceback.format_exc()
            if e != last: last = e; print(e, file=sys.stderr, flush=True)
        stop.wait(.06 if app.looker.now or app.looker.line else .2)
    with app.lock: app.remember(); app.store()


if __name__ == '__main__': main()
