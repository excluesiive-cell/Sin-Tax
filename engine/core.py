"""Sin Tax without a window: everything the app knows and does. api.py puts it behind the page.
It reads the clipboard and the game's log. The only thing it ever sends the game is the Ctrl+C you ask for with the check button."""
import ctypes, ctypes.wintypes as wt, itertools, json, os, queue, shutil, statistics, subprocess, threading, time, webbrowser, winreg
import brain, builds, craft, deals, demand, engine as E, hotkey, lookup, plan, sync, watch

HOME = os.environ.get('SINTAX_HOME') or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
KEEP, REFRESH = 200, 30 * 60
path = lambda name: os.path.join(HOME, name)
TEST = os.environ.get('SINTAX_TEST_ADDR')      # a test copy leaves the add-on, the clipboard, the check button and the game's log to the real one
num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
CONF = {'league': 'Conquerors of Wraeclast', 'min_chaos': 1.0, 'theme': 'dark', 'look': 'hood', 'button': 'Off', 'motion': True, 'budget': '5 Divine',
        'deal_kind': 'all', 'deal_cur': 'any', 'overlay': True, 'alpha': 96, 'share': False}

u32, k32 = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')
u32.GetClipboardData.restype = wt.HANDLE; u32.GetClipboardData.argtypes = (wt.UINT,); u32.OpenClipboard.argtypes = (wt.HWND,)
k32.GlobalLock.restype = ctypes.c_void_p; k32.GlobalLock.argtypes = k32.GlobalUnlock.argtypes = k32.GlobalSize.argtypes = (wt.HGLOBAL,); k32.GlobalSize.restype = ctypes.c_size_t


def clipboard():
    """The text on the clipboard; '' when there is none, None when another program is holding it."""
    if not u32.OpenClipboard(None): return None
    try:
        h = u32.GetClipboardData(13)            # CF_UNICODETEXT
        p = h and k32.GlobalLock(h)
        if not p: return ''
        try: return ctypes.string_at(p, min(k32.GlobalSize(h), 4_000_000) & ~1).decode('utf-16-le', 'replace').split('\0', 1)[0]
        finally: k32.GlobalUnlock(h)
    finally: u32.CloseClipboard()


def wording(title):
    """engine title -> (small line, big line, short text for the list)"""
    for start, small, big, short in (('SELL FOR ', 'Sell now for', '%s', '%s'), ('BARGAIN ', 'Bargain tab', '%s', '%s'), ('TRY ', 'Start at', '%s', 'Try %s'),
                                     ('STACK UP TO ', 'Stack up', 'Save up to %s', 'Save to %s'), ('LISTED FOR ', 'Listed for', '%s', 'Listed %s'),
                                     ('DROP TO ', 'Listed, no buyer yet', 'Drop to %s', 'Drop to %s'), ('RAISE TO ', 'Listed too cheap', 'Raise to %s', 'Raise to %s'),
                                     ('HOLD AT ', 'Listed, lowest price', 'Hold at %s', 'Hold %s')):
        if title.startswith(start): x = title[len(start):]; return small, big % x, short % x
    return {'BREAK DOWN': ('Not worth listing', 'Break it down', 'Break down'), 'TIME TO BREAK DOWN': ('No buyers', 'Break it down', 'Break down'),
            'IDENTIFY IT FIRST': ('Not yet', 'Identify it first', 'Identify'), 'KEEP IT: THIS IS MONEY': ('This is money', 'Keep it', 'Keep'),
            'LOOK IT UP FIRST': ('Could be special', 'Look it up first', 'Look it up'), 'NO MARKET PRICE': ("Can't price this", 'No market price', 'No price')}.get(title, ('', title.capitalize(), title.capitalize()))


def bring(folder):
    """Copy what an older Sin Tax saved. -> how many items and sales it had, or None. The old files are only read."""
    for d in (folder, os.path.join(folder, 'app')):
        try:
            with open(os.path.join(d, 'saved.json'), encoding='utf-8') as f: old = json.load(f)
            if not isinstance(old, dict) or not isinstance(old.get('items'), list): continue
        except (OSError, ValueError): continue
        os.makedirs(HOME, exist_ok=True)
        if os.path.exists(path('saved.json')): shutil.copy2(path('saved.json'), path('saved before import %s.json' % time.strftime('%Y-%m-%d %H%M%S')))
        for name in ('saved.json', 'settings.json', 'demand.json'):
            try: shutil.copy2(os.path.join(d, name), path(name))
            except OSError: pass
        return len(old['items']), len(old.get('sales') or [])


class Core:
    BUTTONS = ('Off', *hotkey.BUTTONS)

    def __init__(self):
        self.lock = threading.RLock(); self.news_flag = threading.Condition(self.lock); self.version = 1; self.ids = itertools.count(1)
        os.makedirs(HOME, exist_ok=True); self.first = not os.path.exists(path('saved.json')); self.brought = None
        if self.first and 'SINTAX_NO_IMPORT' not in os.environ: self.brought = bring(os.path.join(os.path.expanduser('~'), 'Documents', 'PoE2 Price Checker'))
        self.q, self.inbox, self.server, self.tried_port = queue.Queue(), queue.Queue(), None, 0
        self.seq, self.born = u32.GetClipboardSequenceNumber(), time.time()
        self.begin()
        if not TEST: hotkey.watch(lambda: self.conf['button'])

    def begin(self):
        """Read everything saved; also after bringing data over from an older copy."""
        self.conf = dict(CONF)
        try:
            with open(path('settings.json'), encoding='utf-8') as f: got = json.load(f)
            self.conf.update({k: v for k, v in got.items() if k in CONF and (num(v) if num(CONF[k]) else type(v) is type(CONF[k]))})
        except (OSError, ValueError, AttributeError): pass
        if self.conf['deal_kind'] not in deals.KINDS: self.conf['deal_kind'] = 'all'
        if self.conf['deal_cur'] not in deals.MONEY: self.conf['deal_cur'] = 'any'
        if self.conf['button'] not in self.BUTTONS: self.conf['button'] = 'Off'
        self.market, self.catalog = E.Market(), []
        self.sales, self.nudge, self.timed, self.waiting, self.news = [], 0.0, 0, [], ''
        self.items, self.sel, self.loading, self.tried, self.error, self.state = [], None, False, 0, '', None; self.scanned, self.scans = None, 0; self.sold_now = 0
        d = self.restore()
        self.hidden = [x for x in d['hidden'] if isinstance(x, str)] if isinstance(d.get('hidden'), list) else []
        self.flash, self.arrived, self.linked, self.checked, self.trouble, self.looked, self.missed = ('', 0), [], 0, 0, '', 0, 0
        self.pace = sync.Pace([t for t in d['asked'] if num(t)] if isinstance(d.get('asked'), list) else [], d['until'] if num(d.get('until')) else 0)
        self.log = sync.Log(None if TEST else sync.find_log())
        self.signed, self.signing, self.who, self.who_asked = None, 0, threading.Event(), 0      # signed in to the trade site? None = not known
        self.looker, self.eased, self.cut_off, self.told = lookup.Looker(), time.time(), False, set()
        self.looker.pace.restore(d.get('searches')); self.blocked = self.looker.pace.until
        self.finder, self.watching, self.used, self.left = deals.Finder(d.get('opened')), watch.sound(d.get('watching')), None, 0         # used = (item you just crafted on, when)
        old = d.get('tally') if isinstance(d.get('tally'), dict) else {}; self.tally = {k: int(old[k]) if num(old.get(k)) else n for k, n in (('scans', len(self.items) + len(d.get('sales') or [])), ('deals', len(self.finder.opened)))}      # how much you ever checked and opened, for medals
        self.wasted = [x for x in d['wasted'] if num(x)] if isinstance(d.get('wasted'), list) else []
        self.library = builds.Library(HOME, path('BuildPlanner') if TEST else None)
        self.demand = demand.Demand(path('demand.json'))
        self.relearn(); self.refresh()

    def import_from(self, folder):
        got = bring(folder)
        if not got: return {'ok': False, 'error': "I didn't find a saved Sin Tax in that folder."}
        if self.server: s, self.server = self.server, None; threading.Thread(target=lambda: (s.shutdown(), s.server_close()), daemon=True).start()
        self.begin(); self.brought = got; self.changed(); return {'ok': True, 'items': got[0], 'sales': got[1]}

    def link_up(self, now):
        """Listen for the Chrome add-on. The port is busy while an older Sin Tax is still open, so keep trying."""
        if TEST or self.server or now - self.tried_port < 4: return
        self.tried_port = now
        self.server = sync.serve(lambda: self.conf['league'], self.pace, self.inbox, jobs=self.looker.jobs, who=self.who); self.changed()

    # ---------------------------------------------------------------- automatic sales
    def say(self, text, secs): self.flash = text, time.time() + secs; self.changed()

    def watch(self):
        """Ange's lines in the game log, and whatever the Chrome add-on brought."""
        now = time.time()
        if now - self.looked > 2:
            self.looked = now
            if self.log.path and self.log.sold():
                self.pace.sale = now
                self.say('Something sold! ' + ('Details come within about 15 minutes.' if now - self.linked < 180 else 'Copy your sales history to see what.'), 90)
            if self.flash[0] and now > self.flash[1]: self.flash = '', 0; self.changed()
        self.ask_signed(now)
        try:
            while True:
                d = self.inbox.get_nowait()
                if 'signed' in d: self.told_signed(d['signed'], now); continue
                if d.get('waiting'):
                    if now - self.looker.alive > 60: self.changed()
                    self.looker.alive = now; continue
                if 'found' in d:
                    if self.looker.found(d['found'], now): self.remember()
                    self.changed(); continue
                if d.get('hello'):
                    if now - self.linked > 180: self.changed()
                    self.linked = now; continue
                if d.get('checked'):
                    s = d.get('status')
                    if s in (200, 401, 403): self.told_signed(s == 200, now)
                    self.trouble = '' if s == 200 else "Open pathofexile.com/trade2 in Chrome and log in, so I can read your sales." if s in (401, 403) else \
                        'The trade site asked me to slow down. Trying again in an hour.' if s == 429 else "Couldn't reach your sales history. Trying again soon."
                    if s == 200: self.checked = now
                    self.remember(); self.changed()
                if d.get('league') == self.conf['league'] and d.get('sales'): self.arrived.append(d['sales'])
        except queue.Empty: pass
        if self.arrived and self.market.when: self.take_sales()
        if self.looker.pace.until > self.blocked + 60: self.blocked = self.looker.pace.until; self.remember()          # a lockout must be known after a restart too
        if self.looker.tick(self.conf['league'], now): self.changed()
        if self.market.when and self.finder.tick(self.looker, self.market, now): self.changed()
        left = round(self.looker.eta(self.sel, now)[1] / 5) if self.sel and self.looker.busy(self.sel) else 0
        if left != self.left: self.left = left; self.changed()             # the seconds shown count down
        off = self.looker.stuck(now, self.born)
        if off != self.cut_off: self.cut_off = off; self.changed()         # say so instead of spinning
        if now - self.eased > 300 and self.looker.pace.used(now) < 100 and not self.looker.now and not self.looker.line and now - self.looker.alive < 60 and self.market.when:
            self.eased = now        # quiet moment, and plenty of searches left: recheck the shop once a day, then anything never checked
            old = next((i for i in self.items if i.get('track') and now - max((i.get('look') or {}).get('when', 0), i.get('look_tried', 0)) > 86400 and self.can_look(i)), None)
            old = old or next((i for i in self.items if not i.get('look') and not i.get('look_tried') and self.can_look(i)), None)
            if old: old['look_tried'] = now; self.looker.ask(old, False)

    def ask_signed(self, now):
        """Have the add-on see whether you are signed in: often while you are signing in, else once an hour."""
        if self.signing and now - self.signing > 300: self.signing = 0; self.changed()
        if now - self.looker.alive < 60 and now - self.who_asked > (8 if self.signing else 3600 if self.signed is not None else 300): self.who_asked = now; self.who.set()

    def told_signed(self, yes, now):
        if yes not in (True, False): return
        if yes and self.signing:
            self.signing = 0; self.trouble = ''; self.pace.sale = now       # read the sales history soon
            self.say('Signed in to the trade site.', 20)
        if yes != self.signed: self.signed = yes; self.changed()

    def account(self):
        """-> (line, button, 'in' / 'out' / 'wait')"""
        linked = time.time() - max(self.linked, self.looker.alive) < 180
        if self.signing:
            if not self.looker.stuck(time.time(), self.born): return 'Waiting for you…', 'Open it again', 'wait'
            return ('Reload the add-on' if time.time() - self.linked < 180 else 'Chrome not connected'), 'Open it again', 'out'      # nothing can tell me you signed in
        if self.signed and linked: return 'Trade site: signed in', 'Open trade site', 'in'
        return ('Trade site: signed out' if self.signed is False and linked else 'Trade site' if linked else 'Chrome not connected'), 'Sign in', 'out'

    def in_chrome(self, url):
        """Open a page in Chrome, where the add-on is; else in the usual browser."""
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try: subprocess.Popen([winreg.QueryValue(hive, r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe'), url]); return
            except OSError: pass
        webbrowser.open(url)

    def sign_in(self):
        """Opens the PoE 2 trade page, where you log in on the site itself. Its plain login page is the PoE 1 site."""
        self.signing, self.who_asked = time.time(), time.time(); self.in_chrome(E.trade_page(self.conf['league'])); self.changed()

    def open_deal(self, d):
        """Show a deal on the trade site, and remember you have been there."""
        self.in_chrome(E.result_link(d['query'], d['league'])); self.finder.open(d); self.tally['deals'] += 1; self.remember(); self.changed()

    def trade_site(self): self.in_chrome(E.trade_page(self.conf['league']))

    def can_look(self, it):
        if 'can_look' not in it: it['can_look'] = bool(lookup.steps(it))
        return it['can_look']

    def look_up(self, it):
        """Ask the trade site, through Chrome, what others want for this."""
        if self.looker.ask(it): self.changed()

    def take_sales(self):
        todo, self.arrived = self.arrived, []
        for rows in todo:
            got, missed = E.read_api(rows, self.market)
            before = json.dumps(self.sales)
            self.sales, self.items, new = E.sync(self.sales, self.items, got, self.hidden)
            if self.sel not in self.items: self.sel = self.items[0] if self.items else None
            self.missed = missed
            if new:
                last = new[-1]
                self.sold_now = self.sold_now + 1; self.say('Sold: %s for %s' % (last['title'], last['text']) if len(new) == 1 else '%d new sales, %s in all' % (len(new), self.market.price(sum(x['ask'] for x in new))), 120)
            if json.dumps(self.sales) != before: self.relearn(); self.remember(); self.changed()

    def sales_note(self):
        """The line under the Sales heading."""
        if self.trouble: return self.trouble
        if time.time() - self.linked < 180:
            t = max([self.checked] + self.pace.asked[-1:])
            return 'Updates by itself. ' + ('Last checked %s ago.' % E.ago((time.time() - t) / 3600) if t else 'First check is on its way.') + (' Skipped %d I could not read.' % self.missed if self.missed else '')
        if self.pace.asked: return "Not updating right now. Open Chrome to start it again."
        return self.news or 'Press Sold on an item, or copy your merchant history from the trade site (Ctrl+A, Ctrl+C).'

    def import_sales(self):
        """Needs prices first, to turn every currency into Divine."""
        todo, self.waiting = self.waiting, []
        for text, when in todo:
            got, missed = E.read_history(text, self.market, when)
            self.sales, n = E.merge(self.sales, got)
            self.news = 'Imported %d sale%s.' % (n, '' if n == 1 else 's') if n else 'Those sales are already here.'
            if missed: self.news += ' Skipped %d I could not price.' % missed
            self.relearn(); self.remember()
        self.changed()

    def changed(self):
        with self.lock: self.version += 1; self.news_flag.notify_all()

    def find_item(self, i): return next((x for x in self.items if x.get('id') == i), None)

    def add(self, it): it['id'] = next(self.ids); return it

    def restore(self):
        try:
            with open(path('saved.json'), encoding='utf-8') as f: d = json.load(f)
            if not isinstance(d, dict): raise ValueError
        except OSError: return {}
        except ValueError:      # damaged: keep it aside, there may be sales in it worth rescuing
            try: os.replace(path('saved.json'), path('saved.json.damaged'))
            except OSError: pass
            return {}
        num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
        lst = lambda k: d[k] if isinstance(d.get(k), list) else []
        track, looks, modes, crafts = lst('track'), lst('looks'), lst('modes'), lst('crafts')
        for n, text in enumerate(lst('items')):
            it = E.parse(text) if isinstance(text, str) else None
            if not it: continue
            t = track[n] if n < len(track) else None
            if isinstance(t, dict) and all(num(t.get(k)) for k in ('ask', 'listed', 'changed')) and isinstance(t.get('text'), str) and t.get('kind'): it['track'] = t
            w = crafts[n] if n < len(crafts) else None
            if isinstance(w, dict) and num(w.get('start')) and num(w.get('spent')) and isinstance(w.get('steps'), list): it['craft'] = w
            if n < len(modes) and modes[n] in plan.MODES: it['mode'] = modes[n]
            k = looks[n] if n < len(looks) else None
            if lookup.sound(k): it['look'] = k
            self.items.append(self.add(it))
            if n == d.get('sel'): self.sel = it
        self.trim()
        self.sales = [x for x in lst('sales') if isinstance(x, dict) and num(x.get('ask')) and num(x.get('sold')) and isinstance(x.get('title'), str)]
        return d

    def trim(self):
        """Forget the oldest unlisted items past the limit; listed ones are never dropped."""
        while len(self.items) > KEEP:
            old = next((i for i in reversed(self.items) if not i.get('track') and not i.get('craft') and i is not self.sel), None)
            if old is None: break
            self.items = [i for i in self.items if i is not old]

    def remember(self):
        sel = next((n for n, i in enumerate(self.items) if i is self.sel), None)
        d = {'sel': sel, 'items': [i['text'] for i in self.items], 'track': [i.get('track') for i in self.items], 'looks': [i.get('look') for i in self.items], 'modes': [i.get('mode') for i in self.items], 'crafts': [i.get('craft') for i in self.items], 'watching': self.watching, 'wasted': self.wasted, 'sales': self.sales,
             'hidden': self.hidden[-1000:], 'tally': self.tally, 'opened': deals.sound(self.finder.opened), 'asked': self.pace.asked, 'until': self.pace.until, 'searches': self.looker.pace.saved()}
        try:        # write a copy first, so a crash can't leave a half-written file
            with open(path('saved.json.tmp'), 'w', encoding='utf-8') as f: json.dump(d, f)
            os.replace(path('saved.json.tmp'), path('saved.json'))
        except OSError: pass

    def store(self):
        try:
            with open(path('settings.json'), 'w', encoding='utf-8') as f: json.dump(self.conf, f)
        except OSError: pass

    def select(self, it): self.scanned = None; self.sel = it; self.changed(); self.remember()

    def clear(self):
        """Clears what you only checked. Listed items stay until sold or removed."""
        self.items = [i for i in self.items if i.get('track') or i.get('craft')]
        if self.sel not in self.items: self.sel = None
        self.changed(); self.remember()

    def discard(self, it):
        """Taken off the list by hand: what was spent crafting it is gone."""
        if it.get('craft'): self.wasted.append(it['craft']['spent'])
        self.remove(it)

    def use(self, it):
        """You did what the guide said: write down what it cost."""
        g = self.crafting(it)
        if not g or g['kind'] != 'craft' or it.get('waiting'): return
        w = it.get('craft') or {'start': it['crafted'][0][1] or 0, 'spent': 0, 'steps': []}
        it['craft'] = {**w, 'spent': w['spent'] + g['cost'], 'steps': w['steps'] + [[g['title'], g['cost']]]}
        it['waiting'] = True; self.used = it, time.time(); self.changed(); self.remember()

    def unuse(self, it):
        w = it.get('craft'); it.pop('waiting', None); self.used = None
        if w:
            left = w['steps'][:-1]; it['craft'] = {**w, 'steps': left, 'spent': sum(s[1] for s in left)}
            if not left: it.pop('craft')
        self.changed(); self.remember()

    def carry(self, new):
        """Is this copy the item you just crafted on? Then it takes over its costs, and the old copy goes."""
        old, when = self.used or (None, 0)
        if not old or time.time() - when > 1800 or not any(i is old for i in self.items) or new['text'] == old['text']: return
        if new['class'] != old['class'] or new['ilvl'] != old['ilvl'] or new['rarity'] == 'Unique' or brain.base_of(new) != brain.base_of(old): return
        a, b = ({l for l, k in i['mods']} for i in (old, new))
        if old['rarity'] == 'Rare' and new['names'][0] != old['names'][0] or old['rarity'] == 'Magic' and not a & b: return
        new['craft'] = old['craft']; new['mode'] = old.get('mode'); self.used = None
        if old.get('track'): new['track'] = old['track']
        self.items = [i for i in self.items if i is not old]

    def craft_sums(self):
        """-> (profit from what sold, how many sold, spent on what has not sold yet)"""
        done = [x for x in self.sales if isinstance(x.get('craft'), dict)]
        return sum(x['ask'] - x['craft']['start'] - x['craft']['spent'] for x in done) - sum(self.wasted), len(done), sum(i['craft']['spent'] for i in self.items if i.get('craft'))

    def pick_deal(self, key, value):
        """What to look for, or in which currency. A hunt that is going on starts over with it."""
        if self.conf[key] == value: return
        self.conf[key] = value; self.store(); f = self.finder; going = f.on; f.stop(); f.error = ''; f.kind, f.cur = self.conf['deal_kind'], self.conf['deal_cur']
        if not (going and self.find_deals(self.conf['budget'])): self.changed()

    def find_deals(self, text):
        """False when the budget is unclear."""
        n, cur = E.amount(text, self.catalog)
        if not cur or not n > 0 or not self.market.when or not any(ch.isdigit() for ch in text) or cur['name'] not in ('Divine Orb', 'Chaos Orb', 'Exalted Orb'): return False
        self.conf['budget'] = text.strip(); self.store()
        self.finder.start(self.market, n * cur['price'], self.conf['min_chaos'] / self.market.rates['chaos'], self.conf['deal_kind'], self.conf['deal_cur'], self.demand if self.demand.ready(self.conf['league']) else None); self.changed(); return True

    def toggle_watch(self, x):
        if self.watching.pop(watch.key(x), None) is None: watch.add(self.watching, x)
        self.changed(); self.remember()

    def hold(self, it):
        """A stack worth selling is watched by itself for a week."""
        if it['rarity'] == 'Unique' or not self.market.when: return
        names = {it['names'][-1], '%s (Level %d)' % (it['names'][-1], it['level'])}
        x = next((x for x in self.catalog if x['vol'] is not None and x['name'] in names), None)
        if x and x['price'] * it['stack'] >= self.conf['min_chaos'] / self.market.rates['chaos']: watch.add(self.watching, x, it['stack'])

    def unseen(self): return sum(1 for w in self.watching.values() if w.get('news') and not w['news'].get('seen'))

    def seen(self):
        for w in self.watching.values():
            if w.get('news'): w['news']['seen'] = True

    def alerts(self):
        got = watch.check(self.watching, self.catalog)
        if got: self.say(watch.words(*got[0]) if len(got) == 1 else '%d prices you watch moved a lot. See Market, Watching.' % len(got), 180)
        self.remember()

    def remove(self, it):
        n = next((k for k, i in enumerate(self.items) if i is it), 0)
        self.items = [i for i in self.items if i is not it]
        self.sel = self.items[min(n, len(self.items) - 1)] if self.items else None
        self.changed(); self.remember()

    def suggested(self, it):
        """What the price box starts with."""
        res = self.judge(it)
        if not res: return ''
        if it.get('track'): return self.market.price(res['new'], True) if res.get('new') else it['track']['text']
        if it.get('note'): return it['note']         # already priced in the shop
        return self.market.price(res['ask'], True) if res['ask'] else ''

    def can_track(self, it):
        res = self.judge(it)
        return bool(res) and (bool(it.get('track')) or res['verdict'] in (E.SELL, E.BARGAIN) or res['title'].startswith(('TRY', 'NO MARKET', 'LOOK IT')))

    def read_price(self, it, text):
        """'5 chaos' -> (divine, '5 Chaos'); a bare number borrows the suggested currency. None if unclear."""
        text = (text or '').strip()
        if text.replace(',', '').replace('.', '', 1).isdigit():
            text += ' ' + (self.suggested(it).split(' ') + [''])[1]
        if not any(ch.isalpha() for ch in text) or not any(ch.isdigit() for ch in text): return None
        n, cur = E.amount(text, self.catalog)
        if not cur or cur['name'] not in ('Divine Orb', 'Chaos Orb', 'Exalted Orb') or n <= 0: return None
        return n * cur['price'], '%s %s' % (format(n, ',.10g'), cur['name'][:-4])

    def list_it(self, it, text=None):
        """Mark as listed, or change the price of something already listed. False if the price is unclear."""
        got = self.read_price(it, self.suggested(it) if text is None else text)
        if not got: return False
        now, t = time.time(), it.get('track')
        if t: t.update(ask=got[0], text=got[1], changed=now)
        else:
            res = self.judge(it)
            it['track'] = {'ask': got[0], 'text': got[1], 'listed': now, 'changed': now, 'kind': res['verdict'], 'value': res['value'], 'base': res['base']}
        self.changed(); self.remember(); return True

    def sold(self, it, text=None):
        t = it.get('track')
        got = self.read_price(it, (t['text'] if t else self.suggested(it)) if text is None else text)
        if not got: return False
        self.sales.append({'title': self.title(it), 'ask': got[0], 'text': got[1], 'sold': time.time(), 'listed': t and t['listed'],
                           'value': t and t['value'], 'base': t and t['base'], 'item': it['text'], 'track': t, 'craft': it.get('craft')})
        self.relearn(); self.remove(it); return True

    def undo_sale(self, sale):
        self.sales = [x for x in self.sales if x is not sale]
        if sale.get('id'): self.hidden.append(sale['id'])       # or the next check would bring it back
        it = E.parse(sale.get('item') or '')
        if it:
            if sale.get('track'): it['track'] = sale['track']
            if isinstance(sale.get('craft'), dict): it['craft'] = sale['craft']
            self.items.insert(0, self.add(it)); self.sel = it
        self.relearn(); self.changed(); self.remember()

    def toggle_lucky(self, sale):
        """A lucky sale still counts as earned, but never sets a price."""
        sale['lucky'] = not sale.get('lucky'); self.changed(); self.remember()

    def relearn(self): self.nudge, self.timed = E.learn(self.sales, [i['track'] for i in self.items if i.get('track')], time.time())

    def configure(self, league, min_chaos):
        if (league, min_chaos) == (self.conf['league'], self.conf['min_chaos']): return
        new = league != self.conf['league']
        self.conf.update(league=league, min_chaos=min_chaos); self.store()
        if new: self.market, self.catalog, self.error, self.finder, self.watching = E.Market(), [], '', deals.Finder(), {}; self.loading = False; self.refresh()
        self.changed()

    def title(self, it):
        return ('%s × %s' % (format(it['stack'], ','), it['names'][0])) if it['stack'] > 1 else it['names'][0]

    def judge(self, it):
        if not self.market.when: return None
        # worked out again only when something it depends on changed, so scrolling stays smooth
        t, now = it.get('track'), time.time()
        key = (id(self.market), self.market.when, self.conf['min_chaos'], self.nudge, id(self.sales), len(self.sales), sum(1 for x in self.sales if x.get('lucky')), (it.get('look') or {}).get('when'), it.get('mode'),
               it.get('note'), t and (t['ask'], t['changed'], t['text']), int(now / 60))
        old = it.get('judged')
        if old and old[0] == key: return old[1]
        res = E.advise(it, self.market, self.conf['min_chaos'], self.nudge, self.sales)
        if t: res = E.follow(t, res, self.market, now)
        it['judged'] = key, res; return res

    def crafting(self, it):
        """The crafting guide's answer for this item, or None when there is nothing to craft."""
        res = self.judge(it)
        if not res: return None
        if 'craftable' not in it: it['craftable'] = craft.craftable(it)
        if not it['craftable']: return None
        plain = E.advise({**it, 'mode': None, 'note': None}, self.market, self.conf['min_chaos'], self.nudge, self.sales)       # what it is worth, not how you want to sell it
        now = craft.safe(plain); key = (self.market.when, now, plain['ask'])
        if (it.get('crafted') or [0])[0] != key: it['crafted'] = key, craft.guide(it, self.market, now, plain['ask'])
        return it['crafted'][1]

    def try_craft(self, it):
        """Should you craft on it before selling? -> (yes or no, one line that says so), or None when there is nothing to say."""
        g = self.crafting(it)
        if not g: return None
        res = self.judge(it)
        if craft.advised(g, it):
            t = it.get('track'); return True, ('Craft it first: ' if not t else 'You could still craft it: ') + g['title'] + (', about ' + self.market.price(g['cost']) if g['cost'] else '')
        return False, 'Do not craft it. ' + ('Sell it as it is.' if res['ask'] else 'It is not worth the currency.')

    def set_mode(self, it, mode): it['mode'] = mode; self.changed(); self.remember()

    def due(self):
        """Listed items whose price should change now."""
        return [i for i in self.items if i.get('track') and (self.judge(i) or {}).get('new')]

    def status(self):
        if self.flash[0]: return self.flash[0], 'sell'
        m = self.market
        if m.when:
            t = time.strftime('%I:%M %p', time.localtime(m.when)).lstrip('0')
            if self.error: return "Couldn't refresh, using prices from " + t, 'look'
            if m.missing: return 'Updated %s. Missing: %s' % (t, ', '.join(m.missing)), 'look'
            return 'Live prices, updated ' + t, 'sell'
        if self.error: return "Couldn't get prices. Check the league name in settings; trying again in a minute.", 'no'
        return 'Getting live prices…', 'look'

    def refresh(self):
        if self.loading: return
        self.loading, self.tried = True, time.time()
        lg = self.conf['league']
        def work():
            m = E.Market()
            try: m.load(lg); self.q.put((lg, m, None))
            except Exception as x: self.q.put((lg, None, x))
            self.demand.refresh(lg)
        threading.Thread(target=work, daemon=True).start()

    def tick(self):
        try:
            while True:
                lg, m, err = self.q.get_nowait()
                self.loading = False
                if lg != self.conf['league']: self.refresh(); continue
                self.error = str(err) if err else ''
                if m: self.market, self.catalog = m, E.catalog(m); self.alerts()
        except queue.Empty: pass
        if not self.loading and time.time() - self.tried > (60 if self.error else REFRESH): self.refresh()
        state = (self.status(), self.market.when, int(time.time() / 60))
        if state != self.state:
            self.state = state; self.changed()
            if self.market.when:
                late = {(id(i), i['track']['changed']) for i in self.due()}
                if late - self.told: self.say('%d listed item%s a new price. See My items.' % (len(late), ' needs' if len(late) == 1 else 's need'), 60)
                self.told = late
        self.link_up(time.time()); n = u32.GetClipboardSequenceNumber()
        fed = path('test clipboard.txt') if TEST else ''
        if fed and os.path.exists(fed) or not TEST and n != self.seq:
            if fed:
                with open(fed, encoding='utf-8') as f: text = f.read()
                os.remove(fed)
            else: text = clipboard()
            if text is None: return            # another program is holding it: look again in a moment
            self.seq = n
            it = E.parse(text[:20000]) if text.startswith(('Item Class: ', 'Rarity: ')) else None
            if 'Sold:' in text and E.SOLD.search(text[:400000]): self.waiting.append((text[:400000], time.time()))
            if it:
                # copying gear you already listed brings that entry back up instead of adding a twin
                same = next((i for i in self.items if i.get('track') and i['text'] == it['text'] and i['mods']), None)
                if same: same['note'] = it['note']; it = same
                else: self.carry(it); self.items.insert(0, self.add(it)); self.hold(it)
                if not it.get('look') or time.time() - it['look']['when'] > lookup.FRESH: self.look_up(it)
                self.sel = self.scanned = it; self.scans += 1; self.tally['scans'] += 1; self.trim()
                self.changed(); self.remember()
        if self.waiting and self.market.when: self.import_sales()
        self.watch()
