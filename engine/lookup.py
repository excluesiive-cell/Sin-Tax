"""What others are asking right now. Turns an item into a trade site search the way Exiled Exchange 2 does (its rules, github.com/Kvan7,
MIT; written fresh here): totals for resistance, life, defences and damage, 90% of your rolls, then fewer stats until enough turn up.
The Chrome add-on runs the searches."""
import collections, json, math, os, queue, re, statistics, time
import brain, engine as E

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, 'trade_stats.json')
ENOUGH, FRESH, STALE = 5, 6 * 3600, 48 * 3600       # listings wanted; how long a look stays good; unsold this long = priced too high
SAME = 600                                             # this many seconds an answer is good for another item just like it
GOOD_FOR = 3 * 86400                                # after this a look no longer sets the price
CODES = {'exalted': 'Exalted Orb', 'chaos': 'Chaos Orb', 'divine': 'Divine Orb', 'transmute': 'Orb of Transmutation', 'aug': 'Orb of Augmentation',
         'chance': 'Orb of Chance', 'alch': 'Orb of Alchemy', 'vaal': 'Vaal Orb', 'regal': 'Regal Orb', 'annul': 'Orb of Annulment',
         'artificers': "Artificer's Orb", 'mirror': 'Mirror of Kalandra', 'wisdom': 'Scroll of Wisdom', 'gcp': "Gemcutter's Prism"}
_stats = None


def stats():
    """{mod text with # for numbers: [[number, only for this item's own armour or damage?], ...]}"""
    global _stats
    if _stats is None:
        try:
            with open(FILE, encoding='utf-8') as f: _stats = json.load(f)
        except (OSError, ValueError): _stats = {}
    return _stats


def pack(result):
    """The trade site's full stat list -> the small table above."""
    out = {}
    for g in result:
        if g['id'] not in ('explicit', 'desecrated', 'implicit'): continue
        for e in g['entries']:
            t, local = E.clean(e['text']), e['text'].endswith(' (Local)')
            t = E.template(t.replace(' (Local)', '')).lower().replace('\n', ' ')
            if g['id'] == 'implicit': t = 'implicit ' + t
            row, sid = out.setdefault(t, []), e['id'].split('.')[-1]
            if g['id'] == 'desecrated':
                if row and not any(r[0].startswith('desecrated') for r in row): continue
                sid = 'desecrated.' + sid
            else: sid = g['id'] + '.' + sid
            if [sid, local] not in row: row.append([sid, local])
    return out


def find(line, own, kind=''):
    """-> (trade ids, value) for one mod line; own = its armour or damage is counted on the item itself."""
    t, n = E.template(line).lower(), E.numbers(line); v = sum(n) / len(n) if n else None
    for text, sign in ((t, 1), (t.replace('reduced', 'increased'), -1), (t.replace('increased', 'reduced'), -1)):
        rows = stats().get(kind + text)
        if rows and (sign == 1 or text != t):
            pick = [i for i, local in rows if bool(local) == own] or [i for i, _ in rows]
            return pick[:4], v if v is None else v * sign
    return [], None


def low(v, share=.9):
    """The least a rival may have. Small whole numbers stay whole."""
    x = v - abs(v) * (1 - share)
    return math.floor(x * 10) / 10 if v != int(v) and abs(v) < 10 else math.floor(x + 1e-9)


RES = re.compile(r'#% to (all elemental|(?:(?:fire|cold|lightning|chaos)(?: and )?)+) resistances?$')
OWN = re.compile(r'(#|#%) (to|increased) (maximum )?(armour|evasion|energy shield)( rating)?((,| and) (evasion|energy shield)( rating)?)*$')
HIT = re.compile(r'adds # to # (physical|fire|cold|lightning) damage$|#% increased (physical damage|attack speed)$')
NAME = {'ar': 'armour', 'ev': 'evasion', 'es': 'energy shield', 'dps': 'damage per second', 'pdps': 'physical damage per second'}


def stat(ids, v, label, w, share=.9): return {'ids': ids, 'min': None if v is None else low(v, share), 'label': label, 'w': w}


def tidy(v): return format(v, ',.10g')


def spans(item):
    """{mod line: [roll, lowest, highest]} where the copied text shows the range."""
    at = {}
    for raw in item['text'].split('\n'):
        m = brain.SPOT.search(raw)
        if m: at[re.sub(r'\s*\([a-z]+\)$', '', re.sub(r'(?<=\d)\(' + E.NUM + r'(?:-' + E.NUM + r')?\)', '', raw.strip()))] = [float(x) for x in m.groups() if x]
    return at


def traits(item):
    """Everything a buyer could search this item by, most valuable first."""
    kind, slot, out = brain.kind_of(item), brain.slot_of(item), []
    graded = {l: (g, w) for l, g, w in brain.read(item)}
    def worth(line):
        g = graded.get(line, (.5,))[0]; return brain.wanted(line, slot) * (.25 + .75 * g)
    res, chaos, life, strength, lw, at = 0, 0, 0, 0, 0, spans(item)
    armour = [(k, float(m[1].replace(',', '')) * brain.polish(item)) for k, n in (('ar', 'Armour'), ('ev', 'Evasion Rating'), ('es', 'Energy Shield'))
              for m in [re.search(r'^%s: ([\d,]+)' % n, item['text'], re.M)] if m]
    hit = brain.dps(item) if slot == 'weapon' else None
    if hit and sum(hit) <= 0: hit = None
    own_def = own_hit = 0
    for line, k in item['mods']:
        t, n = E.template(line).lower(), E.numbers(line)
        if k in ('rune', 'enchant') and slot != 'jewel': continue
        m = RES.match(t)
        if m and n:
            if 'all elemental' in m[1]: res += 3 * n[0]
            else: res += n[0] * sum(e in m[1] for e in ('fire', 'cold', 'lightning')); chaos += n[0] * ('chaos' in m[1])
            continue
        if t == '# to maximum life' and n: life += n[0]; lw = max(lw, worth(line)); continue
        if k == 'implicit': continue
        if re.match(r'# to (strength.*|all attributes)$', t) and n: strength += n[0]
        if armour and OWN.match(t): own_def += worth(line); continue
        if hit and HIT.match(t): own_hit += worth(line); continue
        ids, v = find(line, slot == 'weapon')
        if ids:
            s, a = stat(ids, v, line, worth(line)), at.get(line)
            if a and len(a) > 2 and len(n) == 1 and v > 0 and 0 < min(a[1:]) <= v: s['min'] = max(s['min'], min(a[1:]))     # never below its own tier
            out.append(s)
    if res: out.append(stat(['pseudo.pseudo_total_elemental_resistance'], res, '%s%% total elemental resistance' % tidy(res), min(3, res / 32)))
    if chaos: out.append(stat(['pseudo.pseudo_total_chaos_resistance'], chaos, '%s%% chaos resistance' % tidy(chaos), min(2, chaos / 13)))
    if life: out.append(stat(['pseudo.pseudo_total_life'], life + 2 * strength, '%s total life' % tidy(life + 2 * strength), lw))
    if hit:
        # price it by what it is best at
        phys, ele = hit
        k, v = ('pdps', phys) if phys >= .67 * (phys + ele) else ('dps', phys + ele)
        out.append({'eq': k, 'min': low(v), 'label': '%d %s' % (v, NAME[k]), 'w': 2 + own_hit})
    for k, v in armour:
        out.append({'eq': k, 'min': low(v), 'label': '%d %s' % (v, NAME[k]), 'w': (.3 if not own_def else .8 + own_def) / len(armour) ** .5})
    return sorted(out, key=lambda x: -x['w'])


def early(item):
    """Level needed, when it is low enough that levelling players pay extra for it. Else 0."""
    m = re.search(r'^Requires:? Level (\d+)|^Requires: .*?Level (\d+)', item['text'], re.M) if item['rarity'] in ('Rare', 'Magic') and item['class'] not in ('Jewels', 'Charms', 'Waystones') else None
    n = int(m[1] or m[2]) if m else 99
    return n if n <= 55 else 0


def base_name(item):
    charm = item['class'] == 'Charms' and re.search(r"[\w']+ Charm\b", item['names'][-1])
    return charm[0] if charm else brain.base_of(item)


def body(item, picked, name=False, base=False, share=1):
    """One search, in the trade site's own words."""
    both, any_of, eq = [], [], {}
    for s in picked:
        if 'map' in s: continue
        m = s['min']
        if m is not None and share != 1: m = low(m, share)
        v = {} if m is None else {'min': m}
        if 'eq' in s: eq[s['eq']] = v
        elif len(s['ids']) == 1: both.append({'id': s['ids'][0], 'value': v})
        else: any_of.append({'type': 'count', 'value': {'min': 1}, 'filters': [{'id': i, 'value': v} for i in s['ids']]})
    kind, misc, f = {}, {}, {}
    q = {'status': {'option': 'securable'}, 'stats': [{'type': 'and', 'filters': both}] + any_of}
    if name: q['name'], q['type'] = item['names'][0], item['names'][1]; kind['rarity'] = {'option': 'unique'}
    else:
        if base: q['type'] = base_name(item)
        else: kind['category'] = {'option': E.CATEGORY.get(item['class']) or {'Waystones': 'map.waystone'}[item['class']]}
        kind['rarity'] = {'option': 'normal' if item['rarity'] == 'Normal' else 'magic' if item['rarity'] == 'Magic' and item['class'] == 'Jewels' else 'nonunique'}
        if item['class'] != 'Waystones': misc.update(mirrored={'option': 'false'}, sanctified={'option': 'false'})
    if not item['corrupted'] and item['class'] != 'Waystones': misc['corrupted'] = {'option': 'false'}
    if item['rarity'] == 'Normal':
        if item['ilvl'] >= 82: kind['ilvl'] = {'min': 82}
        if item['quality'] > 20: kind['quality'] = {'min': item['quality']}
        if item['sockets'] >= 3: eq['rune_sockets'] = {'min': item['sockets']}
    f['type_filters'] = {'filters': kind}
    need = early(item)
    if need: f['req_filters'] = {'filters': {'lvl': {'max': need}}}
    if misc: f['misc_filters'] = {'filters': misc}
    if eq: f['equipment_filters'] = {'filters': eq}
    if item['class'] == 'Waystones': f['map_filters'] = {'filters': {s['map']: {'min': s['min'], **({'max': s['min']} if s['map'] == 'map_tier' else {})} for s in picked if 'map' in s}}
    if item['class'] == 'Waystones': q['stats'] = [{'type': 'and', 'filters': []}]
    q['filters'] = f
    return {'query': q, 'sort': {'price': 'asc'}}


MAP = {'IR': ('map_iir', 40), 'PK': ('map_packsize', 20), 'MR': ('map_rare_monsters', 40), 'EF': ('map_magic_monsters', 40), 'DR': ('map_bonus', 100)}


def steps(item):
    if 'steps' in item: return item['steps']           # the deal finder brings its own
    try: return plan(item)
    except (KeyError, ValueError, IndexError, TypeError, AttributeError): return []     # an odd item must never break the app


def plan(item):
    """The searches to try, closest match first: [{'body', 'on': [labels], 'missed': [labels left out]}]. [] = not something to search for."""
    if item['unid'] or item['rarity'] in ('Currency', '') or not stats(): return []
    def step(picked, every, **k):
        return {'body': body(item, picked, **k), 'on': [s['label'] for s in picked] + (['usable at level %d' % early(item)] if early(item) else []), 'missed': [s['label'] for s in every if s not in picked], 'gap': sum(s['w'] for s in every if s not in picked)}
    if item['class'] == 'Waystones' and item['rarity'] != 'Unique':
        f = brain.map_stats(item)
        if len(f) < 2 and item['rarity'] != 'Normal' or 'T' not in f: return []
        tier = {'map': 'map_tier', 'min': int(f['T']), 'label': 'tier %d' % f['T'], 'w': 9}
        good = sorted(({'map': MAP[k][0], 'min': low(f[k]), 'label': '%d%% %s' % (f[k], name), 'w': f[k] / MAP[k][1]} for k, _, name in brain.MAP_LINE if k in MAP and f.get(k, 0) >= MAP[k][1]), key=lambda s: -s['w'])
        return [step([tier] + good[:n], [tier] + good) for n in sorted({len(good), min(2, len(good)), min(1, len(good))}, reverse=True)]
    if item['rarity'] == 'Unique':
        if len(item['names']) < 2: return []
        kinds = varied(item); every = [s for s in kinds if s['w'] >= .5][:4]
        out = [step(every, every, name=True)] if every else []
        if len(every) > 1: out.append(step(every[:1], every, name=True))
        return out + [step([], every, name=True)]
    if item['class'] not in E.CATEGORY and item['class'] != 'Charms' or item['class'] == 'Charms' and not base_name(item): return []
    if item['rarity'] == 'Normal':
        return [step([], [], base=True)] if brain.base_of(item) and (item['ilvl'] >= 82 or item['sockets'] >= 3 or item['quality'] > 20) else []
    every = traits(item); small = item['class'] in ('Jewels', 'Charms')
    if not small: every = [s for s in every if s['w'] >= .45] or every[:2]
    every = every[:6]
    if not every: return []
    n = len(every); sizes = [n] + ([n - 1] if 1 < n <= 4 else [4, 3] if n > 4 else []) + [max(2, n - 2)]
    if item['class'] == 'Charms': return [step(every, every, base=True), step([], every, base=True)]
    return [step(every[:k], every) for k in dict.fromkeys(sizes) if 0 < k <= n]


def varied(item):
    """A unique's own rolls that differ from copy to copy, good ones only: a buyer would not search for a bad roll."""
    out, at = [], spans(item)
    for line, k in item['mods']:
        span = at.get(line)
        if k not in ('explicit', 'implicit') or not span or len(span) < 3 or span[1] == span[2]: continue
        v, a, b = span; roll = (v - a) / (b - a)
        ids, val = find(line, brain.slot_of(item) == 'weapon' or bool(re.search(r'^(Armour|Evasion Rating|Energy Shield): ', item['text'], re.M)) and bool(OWN.match(E.template(line).lower())), 'implicit ' if k == 'implicit' else '')
        level = 'level of' in line.lower() or b - a <= 3 and v == int(v)       # few steps: each one counts
        if not ids or val is None or roll < .6 and not level: continue
        n = E.numbers(line); room = abs(b - a) * .1
        s = stat(ids, val, line, (3 if 'level of' in line.lower() else min(2, max(.6, brain.wanted(line, brain.slot_of(item))))) * (.3 + roll)); s['min'] = val if level else math.floor((val - room) * 10) / 10 if len(n) > 1 or val != int(val) else math.floor(val - room)
        out.append(s)
    return sorted(out, key=lambda s: -s['w'])


# ------------------------------------------------------------------ reading the answer
def worth(row, market):
    """(amount, currency code) -> Divine, None if I don't know that currency."""
    name = CODES.get(row['cur']) or next((n for n in market.stack if n.lower().replace("'", '').replace(' ', '-') == row['cur']), None)
    each = market.stack[name][0] if name in market.stack else {'Divine Orb': 1, 'Chaos Orb': 1 / market.rates['chaos'], 'Exalted Orb': 1 / market.rates['exalted']}.get(name)
    return each and row['amount'] * each


def when(text):
    try: return time.mktime(time.strptime(text[:19], '%Y-%m-%dT%H:%M:%S')) - time.timezone
    except (ValueError, TypeError, OverflowError): return None


def priced(step, item, market):
    """The listings worth comparing, cheapest first: [(divine, row)]. Your own copy does not count."""
    mine = item['names'][0] if item['rarity'] == 'Rare' and len(item['names']) > 1 else None
    got = [(worth(r, market), r) for r in step['rows'] if not (mine and r.get('name') == mine)]
    return sorted(((v, r) for v, r in got if v), key=lambda x: x[0])


def typical(got, now):
    """What to aim for: the 3rd to 7th cheapest, but never above one that has sat unsold for two days."""
    vals = [v for v, _ in got]; mid = statistics.median(vals[2:7] if len(vals) >= 5 else vals[:2])
    old = [v for v, r in got if r.get('at') and now - r['at'] > STALE]
    if len(vals) > 1: mid = min(mid, vals[1] * 2)       # a few dreamers must not pull it far above what a buyer sees first
    return max(min([mid] + old[:1]), vals[0])


def read(look, item, market, now=None):
    """-> None, or {'value', 'close': enough of the same?, 'n', 'total', 'step', 'first': cheapest of the closest, 'got'}"""
    now = now or time.time(); few = None
    for s in look.get('steps', ()):
        got = priced(s, item, market)
        if not got: continue
        if len(got) >= ENOUGH or s is look['steps'][-1] and len(got) >= 3:
            v = typical(got, now)
            return {'value': v, 'close': not few and not s['missed'], 'n': len(got), 'total': s['total'], 'step': s, 'got': got, 'few': few}
        few = few or (got[0][0], len(got), s, got)
    if few: return {'value': None, 'close': False, 'n': few[1], 'total': few[2]['total'], 'step': few[2], 'got': few[3], 'few': few}
    return None


class Pace:
    """Just under the site's limits (3 searches in 5 seconds for your account, 8 in 10 seconds, 15 a minute, 60 per 5 minutes, 600 per 3 hours). Going over locks you out for
    up to half an hour. Other price checkers share them, so the site's own count in every answer has the last word."""
    RULES = ((5, 2), (10, 6), (60, 13), (300, 54))
    LONG, MOST = 10800, 400                    # and this many per 3 hours from every price app together: the site has locked people out well before its 600
    READS = ((4, 5), (12, 14), (300, 88), (10800, 650))          # the same for reading listings, ten at a time (its limits: 6 in 4 seconds, 16 in 12, 100 per 5 minutes)

    def __init__(self): self.sent, self.until, self.others, self.read = collections.deque(maxlen=700), 0, {}, []          # others: {seconds: (searches that were not mine, when)}

    def saved(self): return {'sent': [int(t) for t in self.sent if time.time() - t < self.LONG], 'until': int(self.until)}

    def restore(self, d):
        """What was asked before a restart still counts for the site. Anything odd is dropped."""
        now = time.time(); num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
        if not isinstance(d, dict): return
        if isinstance(d.get('sent'), list): self.sent.extend(sorted(t for t in d['sent'] if num(t) and now - self.LONG < t <= now))
        if num(d.get('until')) and now < d['until'] < now + 3 * 3600: self.until = d['until']

    def used(self, now, at=None):
        """Searches of the last 3 hours, from every app on this connection. at = what will be left of them by then."""
        at = at or now; n, seen = self.others.get(self.LONG, (0, 0))
        return sum(at - t < self.LONG for t in self.sent) + n * max(0, 1 - (at - seen) / self.LONG)         # nobody tells when the others' were, so they fade evenly

    def below(self, now, most):
        """Seconds until fewer than this many searches of the last 3 hours are left."""
        if self.used(now) < most: return 0
        a, b = 0, self.LONG
        while b - a > 20: a, b = ((a + b) / 2, b) if self.used(now, now + (a + b) / 2) >= most else (a, (a + b) / 2)
        return b

    def wait(self, now):
        """Seconds until the next search may go."""
        w = self.until - now
        for span, most in self.RULES:
            recent = [t for t in self.sent if now - t < span]; n, at = self.others.get(span, (0, 0))
            if now - at < span: most = max(1, most - math.ceil(n * 1.3))         # leave them room to go on like that
            if len(recent) >= most: w = max(w, recent[-most] + span - now)
        return max(0, w, self.below(now, self.MOST))

    def room(self, now, pages):
        """May this many pages of listings be read now?"""
        self.read = [t for t in self.read if now - t < self.LONG]
        return all(sum(now - t < span for t in self.read) + pages <= most for span, most in self.READS)

    def answer(self, status, retry, rules, state, now, search=True):
        """The site counts for us too: ease off when any of its windows is nearly full."""
        if status == 429: self.until = max(self.until, now + max(retry, 60))
        for full, used in zip(rules.split(','), state.split(',')):
            a, b = full.split(':'), used.split(':')
            if len(a) == 3 == len(b) and all(x.isdigit() for x in a + b):
                span = int(a[1])
                if search and any(span == s for s, _ in (*self.RULES, (self.LONG, 0))): self.others[span] = max(0, int(b[0]) - sum(now - t < span for t in self.sent)), now
                if int(b[2]): self.until = max(self.until, now + int(b[2]))
                elif int(a[1]) >= 10 and int(b[0]) >= min(int(a[0]) - 1, .92 * int(a[0])): self.until = max(self.until, now + int(a[1]) / 6)


def paused(pace, now):
    """In words, when the wait is a long one. '' = no long wait."""
    w = pace.wait(now)
    if w <= 90: return ''
    t = time.strftime('%I:%M %p', time.localtime(now + w)).lstrip('0')
    return ('The trade site has blocked searches from your internet connection until about %s. It counts every price app you use.' if pace.until - now >= w - 1 else 'I have used most of the searches the trade site allows. The next one can go at about %s.') % t


class Looker:
    """Feeds the add-on one search at a time and collects what comes back on item['look']."""
    def __init__(self):
        self.pace, self.jobs, self.line, self.now, self.alive, self.n = Pace(), queue.Queue(), [], None, 0, 0
        self.recent = {}            # searches of the last minutes, so a second item just like it needs none

    def ask(self, item, front=True):
        """Queue an item. False if there is nothing about it to search for."""
        if item is (self.now or {}).get('item') or any(i is item for i in self.line): return True
        todo = steps(item)
        if not todo: return False
        item.pop('look_error', None)
        self.line.insert(0, item) if front else self.line.append(item)
        del self.line[20:]; return True

    def busy(self, item): return any(i is item for i in self.line) or item is (self.now or {}).get('item')

    def stuck(self, now, since=0):
        """Chrome has not been listening for a minute, so nothing in line can move."""
        return now - max(self.alive, since) > 60

    def tick(self, league, now):
        """Call often. True when something on screen changed."""
        if not self.now and self.line and now - self.alive < 60:
            it = self.line.pop(0); self.now = {'item': it, 'todo': steps(it), 'done': [], 'sent': 0, 'league': league, 'tries': 0}
            if not self.now['todo']: self.now = None; return True
            if not it.get('look') and not it.get('fresh') and self.known(now): return True
        j = self.now
        if not j: return False
        if j['league'] != league: self.now = None; return True
        if j['sent']:
            if now - j['sent'] < 45: return False
            j['sent'] = 0; j['tries'] += 1          # the add-on went quiet mid-search
            if j['tries'] > 1: return self.finish('Chrome did not answer. Try again in a moment.', now)
        if now - self.alive > 120: return self.finish('Chrome closed before I could look.', now)
        pages = max(1, j['item'].get('take', 10) // 10)
        if self.pace.wait(now) or not self.pace.room(now, pages): return False
        while not self.jobs.empty():
            try: self.jobs.get_nowait()
            except queue.Empty: break
        self.n += 1; j['sent'], j['id'] = now, self.n; self.pace.sent.append(now); j['pages'] = pages; self.pace.read += [now] * pages
        self.jobs.put({'id': self.n, 'league': league, 'body': j['todo'][len(j['done'])]['body'], 'take': j['item'].get('take', 10), 'full': bool(j['item'].get('full'))}); return False

    def eta(self, item, now):
        """-> (how many go first, about how many seconds until this one's turn)"""
        n = next((k for k, i in enumerate(self.line) if i is item), -1) + 1; w = self.pace.wait(now)
        return n, w + n * (2.5 if n < 6 and not w else 4.5)

    def known(self, now):
        """Use answers from the last few minutes to the very same search. True when nothing is left to ask."""
        j = self.now; self.recent = {k: v for k, v in self.recent.items() if now - v[0] < SAME}
        while True:
            s = j['todo'][len(j['done'])]; got = self.recent.get(json.dumps([j['league'], s['body']], sort_keys=True))
            if not got: return False
            j['old'] = min(j.get('old', now), got[0]); j['done'].append({**got[1], 'on': s['on'], 'missed': s['missed'], 'gap': s['gap']})
            if self.complete(): return self.finish('', now)

    def complete(self):
        j = self.now; return len(j['done'][-1]['rows']) >= ENOUGH + 1 or len(j['done']) >= len(j['todo'])

    def finish(self, error, now):
        j, self.now = self.now, None; it = j['item']
        if j['done']: it['look'] = {'when': j.get('old', now), 'league': j['league'], 'steps': j['done']}; it.pop('look_error', None)
        elif error: it['look_error'] = error
        return True

    def found(self, d, now):
        """An answer from the add-on."""
        j = self.now; num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1e9 else 0
        search = True               # the search's own limits come first, then those for reading the listings
        for a in d.get('limits') or []:
            if isinstance(a, list) and len(a) == 2:
                self.pace.answer(num(d.get('status')), num(d.get('retry')), str(a[0]), str(a[1]), now, search)
                if '600:10800' in str(a[0]): search = False
        if not j or d.get('id') != j.get('id') or not j['sent']: return False
        st = num(d.get('status')); j['sent'] = 0
        n = j.get('pages', 0); self.pace.read[len(self.pace.read) - n:] = [now] * n           # they were read just now, not when I asked
        if st == 429:
            self.pace.until = max(self.pace.until, now + max(num(d.get('retry')), 60)); j['tries'] += 1
            return self.finish(paused(self.pace, now) or 'The trade site asked me to slow down. Try again in a few minutes.', now) if j['tries'] > 1 or self.pace.wait(now) > 90 else False
        if st in (401, 403): return self.finish('Open pathofexile.com/trade2 in Chrome and log in, then try again.', now)
        if st != 200: return self.finish('The trade site did not answer. Try again in a moment.', now)
        rows = []
        for r in d.get('rows') or []:
            if isinstance(r, dict) and num(r.get('amount')) and isinstance(r.get('cur'), str):
                rows.append({'amount': r['amount'], 'cur': r['cur'][:40], 'at': when(r.get('at')), 'name': str(r.get('name') or '')[:80], **({'base': str(r['base'])[:80]} if j['item'].get('fresh') and r.get('base') else {}),
                             **({'item': r['item']} if j['item'].get('full') and isinstance(r.get('item'), dict) else {})})
        s = j['todo'][len(j['done'])]
        j['done'].append({'on': s['on'], 'missed': s['missed'], 'gap': s['gap'], 'total': int(num(d.get('total'))), 'rows': rows, 'query': str(d.get('query') or '')[:4000]})
        self.recent[json.dumps([j['league'], s['body']], sort_keys=True)] = now, j['done'][-1]
        return self.finish('', now) if self.complete() else False


def sound(k):
    """Is a remembered look whole? Anything odd in the saved file is dropped."""
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool); words = lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v)
    row = lambda r: isinstance(r, dict) and num(r.get('amount')) and r['amount'] > 0 and isinstance(r.get('cur'), str) and (r.get('at') is None or num(r['at']))
    return isinstance(k, dict) and num(k.get('when')) and isinstance(k.get('league'), str) and isinstance(k.get('steps'), list) and bool(k['steps']) and all(
        isinstance(s, dict) and words(s.get('on')) and words(s.get('missed')) and num(s.get('gap')) and num(s.get('total')) and isinstance(s.get('query'), str)
        and isinstance(s.get('rows'), list) and all(map(row, s['rows'])) for s in k['steps'])


def decide(res, item, market, min_chaos, now=None):
    """The answer, once real listings are in. Falls back to what judge() said."""
    now = now or time.time(); look = item.get('look')
    if not look or now - look['when'] > GOOD_FOR or res['verdict'] in (E.INFO, E.STACK): return res
    r = read(look, item, market, now); P, Q = market.price, lambda v: market.price(v, True)
    exalt = 1 / market.rates['exalted']; slot = max(min_chaos / market.rates['chaos'], E.least(market))
    if not r: return {**res, 'why': ['Nobody has one like this for sale right now, so this is from older listings.'] + res['why']}
    v, few, s = r['value'], r['few'], r['step']; unique = item['rarity'] == 'Unique'
    extra = [w for w, yes in (('has extra sockets', item['sockets'] >= 3), ('has an enchant', any(k == 'enchant' for _, k in item['mods'])), ('has high quality', item['quality'] > 20)) if yes]
    if unique and (extra or not r['close']) and res['ask'] and (v is None or res['ask'] >= v * .9): return res     # never throw live listings away for a lower price
    cost = 0 if unique or item['rarity'] == 'Normal' else brain.rune_value(item, market)[0]
    add = cost * .6 if v and cost > max(v * .1, exalt * 3) else 0
    listed = '%s for sale' % (format(r['total'], ',') if r['total'] < 10000 else '10,000+')
    tail = []
    if add: tail.append('Includes about %s for its runes.' % P(add))
    def out(verdict, title, why, ask=None, **k): return {'verdict': verdict, 'title': title, 'why': why + tail, 'ask': ask, 'value': None, 'base': None, 'floor': None, 'live': True, **k}
    if v is None or few and few[0] > v * 1.3:
        start = few[0] * .95 if v is None else min(few[0] * .95, v * 4)
        floor = max(exalt, (v or few[0] * .4) * .8)
        why = ['Only %d just like it %s for sale, from %s.' % (few[1], 'is' if few[1] == 1 else 'are', P(few[0]))]
        if v is not None: why.append('Ones without %s go for about %s.' % (both(s['missed']), P(v)))
        if start < exalt * 1.5: return out(E.BARGAIN, 'BARGAIN ' + Q(max(exalt, start)), why, max(exalt, start))
        return out(E.LOOK, 'TRY ' + Q(start + add), why + ['Start here, then lower it each day until it sells.', 'Do not go below %s.' % P(floor)], start + add, floor=floor, step=.7)
    names = 'like yours' if not s['missed'] else 'close to yours (without %s)' % both(s['missed'])
    first = '%s %s. The cheapest start around %s.' % (listed[0].upper() + listed[1:], names, P(v))
    was = res['ask'] or 0
    if item['rarity'] == 'Rare' and item['class'] != 'Waystones' and was > max(v * 1.5, exalt * 3):
        # my own table, tuned on what really sold, says more: start above the cheap ones, but not far
        start, floor = min(was, max(v * 2.5, exalt * 3)), max(exalt, v * .9)
        why = [first, 'Buyers have paid more for stats like these, so start higher and come down.', 'Not sold after a day? Drop it to %s.' % Q(max(start * .7, floor)), 'Do not go below %s.' % P(floor)]
        return out(E.LOOK, 'TRY ' + Q(start), why, start, floor=floor, step=.7) if start >= slot else out(E.BARGAIN, 'BARGAIN ' + Q(start), why[:2], start)
    if v < exalt * 1.5:
        if r['total'] > 300: return out(E.BREAK, 'BREAK DOWN', [first, 'There are so many that it will hardly sell.', 'Disenchant it or sell it to a vendor.'])
        return out(E.BARGAIN, 'BARGAIN ' + Q(exalt), [first, 'Put it in a cheap shop tab. If nobody buys it in 2 days, break it down.'], exalt)
    base = .1 if r['close'] or s['gap'] < .7 else 0; v += add; ask = max(exalt, v * (1 - base)); floor = max(exalt, v * .7)
    if ask < slot: return out(E.BARGAIN, 'BARGAIN ' + Q(ask), [first, 'Too cheap for a good shop slot, so use a cheap tab.'], ask)
    return out(E.SELL, 'SELL FOR ' + Q(ask), [first, 'This is about 10% under, to sell faster.' if base else 'Yours is a bit better than those, so ask the same.',
               'Not sold after a day? Drop it to %s.' % Q(max(ask * .9, floor)), 'Do not go below %s.' % P(floor)], ask, value=v, base=base, floor=floor)


def both(names):
    short = [re.sub(r'^[+-]?[\d.,]+%? (to |increased |total )?', '', n) for n in names[:2]]
    return ' and '.join(short) + (' and more' if len(names) > 2 else '')
