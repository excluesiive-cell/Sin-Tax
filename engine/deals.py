"""The deal finder: looks for things listed well under the next cheapest one like it. It only looks. You decide, and you buy in game."""
import math, time
import engine as E, brain, demand, listing, lookup

TOP, AGAIN = 6, 30 * 60              # best selling bases searched in one hunt, and how long before one gets its turn again
BATCH, TAKE, FULL, HOPE = 12, 30, 50, 4      # uniques checked by name; listings read in a scan, and in one that reads the stats too; finds of one scan to check
SHARE = 240                         # once this many searches of the site's 3 hours are gone, the rest is for items you check yourself
BUSY, LONG = 10, 45                 # searches a minute and per 5 minutes: leaves room in the site's limit for items you check yourself
LEAST, MANY, OLD = .2, 20, 48 * 3600        # profit wanted, listings needed to resell easily, unsold this long = others passed on it
WORN = 'accessory', 'armour', 'weapon'
KINDS = {'all': 'Everything', 'unique': 'Uniques', 'gear': 'Rare gear', 'jewel': 'Jewels', 'map': 'Maps', 'tablet': 'Tablets'}
MONEY = {'any': 'Any currency', 'divine': 'Divine', 'chaos': 'Chaos', 'exalted': 'Exalted'}

# what buyers look for on rare gear: {part of the site: (how many of these it needs, [(mod or ready id, at least)])}
LEVELS = [('# to level of all %s skills' % k, 2) for k in ('melee', 'spell', 'projectile', 'minion', 'attack')]
SUMS = lambda life, res, chaos: [('pseudo.pseudo_total_life', life), ('pseudo.pseudo_total_elemental_resistance', res), ('pseudo.pseudo_total_chaos_resistance', chaos)]
GOOD = {'armour': (3, SUMS(90, 55, 17) + LEVELS + [('#% increased movement speed', 30), ('# to spirit', 30), ('#% increased rarity of items found', 14), ('#% increased attack speed', 10)]),
        'accessory': (2, SUMS(80, 50, 17) + LEVELS + [('# to spirit', 40), ('#% increased rarity of items found', 14), ('# to all attributes', 18), ('#% increased cast speed', 16), ('#% increased critical damage bonus', 25)]),
        'weapon': (2, LEVELS + [('#% increased physical damage', 120), ('#% increased attack speed', 14), ('#% to critical damage bonus', 25), ('#% increased spell damage', 80), ('#% increased cast speed', 24)]),
        'jewel': (2, [(t, None) for t, _ in brain.JEWEL.values()])}


def wearers(dem, name):
    """How much a unique is wanted, 0.1 to 1: the more classes use it, the easier it sells."""
    n = dem.classes(name) if dem else None
    return 1 if not dem or not dem.uses else .1 + .9 * min(1, (n or 0) / 8)


def candidates(market, budget, slot, done, dem=None):
    """Uniques that sell often and fit the budget, the ones not looked at lately first: [market line]"""
    kinds = {}
    for l in market.stash:
        if l['kind'] != 'PrecursorTablets' and not l['corrupted'] and l['primaryValue']: kinds.setdefault((l['name'], l['baseType']), []).append(l)
    out, low = [], max(slot, 10 / market.rates['exalted'])
    for key, ls in kinds.items():
        a = min(ls, key=lambda l: l['primaryValue']); v = a['primaryValue']
        if max(l['primaryValue'] for l in ls) > v * 1.3: continue            # versions with different prices would look like deals
        if (a['listingCount'] or 0) >= MANY and low <= v <= budget * 1.3: out.append(a)
    return sorted(out, key=lambda l: (done.get((l['name'], l['baseType']), 0), -l['primaryValue'] * min(1, l['listingCount'] / 200) * wearers(dem, l['name'])))


def deal(it, line, market, budget, now=None, cur='any'):
    """Is the cheapest one worth buying to sell again? -> dict or None. You would have to undercut the next cheapest."""
    now = now or time.time(); look = it.get('look')
    if not look: return None
    step = look['steps'][-1]; got = lookup.priced(step, it, market)
    if len(got) < 5 or cur != 'any' and got[0][1]['cur'] != cur: return None
    (buy, row), sell = got[0], min(got[1][0], line['primaryValue']) * .95
    old = row.get('at') and now - row['at']
    if buy > budget or sell - buy < max(buy * LEAST, 3 / market.rates['exalted']) or old and old > OLD: return None
    return dict(name=line['name'], sub=line['baseType'], buy=buy, text='%s %s' % (format(row['amount'], ',.10g'), lookup.CODES.get(row['cur'], row['cur']).replace(' Orb', '')), sell=sell, gain=sell - buy, age=old, when=look['when'],
                query=step['query'], league=look['league'], at=row.get('at'), total=step['total'], odd=buy < sell * .4)


def paid(low, high, market, cur):
    """The price part of a search. None when nothing whole fits in between."""
    each = {'divine': 1, 'chaos': market.rates['chaos']}.get(cur, market.rates['exalted'])
    a, b = max(1, math.ceil(low * each - .01)), math.floor(high * each + .01)
    return {**({'option': cur} if cur != 'any' else {}), 'min': a, 'max': b} if b >= a else None


def ids(t): return [t] if t.startswith('pseudo.') else [i for i, _ in lookup.stats().get(t, ())][:2]


def scan(what, part, price, base=None):
    """One broad search: everything of this kind put up in the last hour for such a price, newest first."""
    kind, stats, misc = {}, [{'type': 'and', 'filters': []}], {'corrupted': {'option': 'false'}}
    if what == 'unique': kind['rarity'] = {'option': 'unique'}
    else:
        kind['category'] = {'option': {'map': 'map.waystone', 'tablet': 'map.tablet'}.get(what, part)}
        if what in ('gear', 'jewel'):
            kind['rarity'] = {'option': 'rare'}; misc['mirrored'] = {'option': 'false'}
            need, good = GOOD[part]
            stats.append({'type': 'count', 'value': {'min': need}, 'filters': [{'id': i, 'value': {} if least is None else {'min': least}} for t, least in good for i in ids(t)]})
        if what == 'map': misc = {}
    f = {'type_filters': {'filters': kind}, 'trade_filters': {'filters': {'price': price, 'indexed': {'option': '1hour'}}}}
    if misc: f['misc_filters'] = {'filters': misc}
    body = {'query': {'status': {'option': 'securable'}, 'stats': stats, 'filters': f}, 'sort': {'indexed': 'desc'}}
    if base: body['query']['type'] = base
    return {'scan': what, 'base': base, 'steps': [{'on': [], 'missed': [], 'gap': 0, 'body': body}], 'take': TAKE if what == 'unique' else FULL, 'full': what != 'unique', 'fresh': True}


def scans(kind, cur, market, budget, low, dem=None, lately=()):
    """The broad searches of one hunt, best first. With sales numbers at hand: only the bases that sell most, the ones not searched lately first."""
    tiny = 1 / market.rates['exalted']
    def bands(what, n, low, part=None, base=None):
        low = max(low, {'divine': 1, 'chaos': 1 / market.rates['chaos']}.get(cur, tiny))
        if budget < low: return []
        n = n if budget > low * 8 else 1; step = (budget / low) ** (1 / n); out = []
        for k in reversed(range(n)):
            p = paid(low * step ** k, low * step ** (k + 1), market, cur)
            if p and p not in out: out.append(p)
        return [scan(what, part, p, base) for p in out]
    def top(n, *parts):
        return [s for b in sorted(dem.best(budget, *parts), key=lambda b: b in lately)[:n] for s in bands('jewel' if parts == ('jewel',) else 'gear', 1, tiny, dem.bases[b][0], b)] if dem else []
    gear = lambda: top(TOP // 2, *WORN) or [s for part in WORN for s in bands('gear', 1, tiny, part)]
    if kind == 'unique': return bands('unique', 3, low)
    if kind == 'gear': return top(TOP, *WORN) or [s for part in WORN for s in bands('gear', 2, tiny, part)]
    if kind == 'jewel': return top(4, 'jewel') or bands('jewel', 3, tiny, 'jewel')
    if kind in ('map', 'tablet'): return bands(kind, 3, tiny)
    u, g = bands('unique', 2, low), gear()
    return [s for x in (u[:1], g[:1], top(1, 'jewel') or bands('jewel', 1, tiny, 'jewel'), g[1:2], u[1:], bands('map', 1, tiny), g[2:], bands('tablet', 1, tiny)) for s in x]


def hopeful(it, pool, market, budget, dem=None):
    """The uniques from a broad search that look too cheap: [market line], best first. Each still gets a proper check."""
    best = {}
    for r in it['look']['steps'][-1]['rows']:
        lines = [l for l in pool.get(r.get('name'), ()) if not r.get('base') or l['baseType'] == r['base']]; buy = lookup.worth(r, market)
        if len(lines) != 1 or not buy or buy > budget: continue
        gain = lines[0]['primaryValue'] * .95 - buy; key = lines[0]['name'], lines[0]['baseType']
        if gain >= wanted(buy, market) and gain > best.get(key, (0,))[0]: best[key] = gain, lines[0]
    return [l for _, l in sorted(best.values(), key=lambda x: -x[0] * wearers(dem, x[1]['name']))][:HOPE]


def wanted(buy, market): return max(buy * LEAST, 3 / market.rates['exalted'])


def rivals(it):
    """The searches that find others at least as good: the closest first. [] = nothing to compare it with."""
    if it['class'] == 'Tablet':
        b = lookup.body(it, [], base=True); b['query']['filters']['type_filters']['filters']['rarity'] = {'option': it['rarity'].lower()}
        return [{'on': [], 'missed': [], 'gap': 0, 'body': b}]
    find = lookup.steps(it)
    return find[1:3] if it['class'] == 'Jewels' and len(find) > 2 else find[:2]           # hardly two jewels share all four stats


def guessed(x, market, slot):
    """What my own price list says it is worth, leaving out prices I only try because I am not sure."""
    r = E.judge(x, market, slot * market.rates['chaos'])
    return (r['floor'] if r.get('step') == .5 else r['ask']) or 0


def promising(it, market, budget, slot, skip=(), cur='any'):
    """Strong items from a broad search, one per set of stats: [item to look for more of], best first."""
    out, had = [], []
    for r in it['look']['steps'][-1]['rows']:
        buy, x = lookup.worth(r, market), listing.item(r.get('item'))
        if not x or not buy or buy > budget or cur != 'any' and r['cur'] != cur or (x['names'][0], r.get('at')) in skip: continue
        try: guess = guessed(x, market, slot)
        except (KeyError, ValueError, IndexError, TypeError, AttributeError, ZeroDivisionError): continue        # an odd item must never stop the hunt
        if x['class'] == 'Jewels': out.append((guess, len(out), {**x, 'fresh': True, 'offer': r, 'guess': None}))          # my list misses most of what makes these sell, so only real listings count
        elif guess * .95 - buy >= max(buy * LEAST, slot): out.append((min(guess, budget * 2) - buy, len(out), {**x, 'fresh': True, 'offer': r, 'guess': guess}))
    good = []
    for _, _, x in sorted(out, key=lambda x: -x[0]):
        x.pop('steps', None); find = rivals(x)
        if not find or find[-1]['body'] in had: continue
        had.append(find[-1]['body']); good.append({**x, 'steps': find})
        if len(good) == HOPE: break
    return good


def flip(it, market, budget, slot, now=None, cur='any', dem=None):
    """The cheapest one for sale with these stats: is it worth buying to sell again? The next cheapest, at least as good, must really cost more. -> dict or None"""
    now = now or time.time(); look = it.get('look')
    if not look: return None
    for s in look['steps']:
        got = sorted(((v, x) for x in s['rows'] for v in [lookup.worth(x, market)] if v), key=lambda x: x[0])
        if len(got) >= 5: break
    else: return None
    (buy, r), (low, x) = got[:2]; old = lambda x: bool(x.get('at')) and now - x['at'] > OLD
    if buy > budget or old(r) or cur != 'any' and r['cur'] != cur: return None
    sell = min(low * (.8 if old(x) else .95), it['guess'] * 1.5 if it['guess'] else 1e9)         # one that sat for days asks too much; and my own list has a say
    if sell - buy < max(buy * LEAST, slot): return None
    what = {'Waystones': 'map', 'Tablet': 'tablet', 'Jewels': 'jewel'}.get(it['class'], 'gear'); base = r.get('base') or it['class']; name = r.get('name') or base; sold = dem.sold(base) if dem and what in ('gear', 'jewel') else None
    if what in ('gear', 'jewel') and (sold or 0) < demand.FEW and dem and dem.best(budget, *(('jewel',) if what == 'jewel' else WORN)): return None            # cheap, but who would buy it from you?
    return dict(name=name, sub=base if base != name else it['class'], buy=buy, text='%s %s' % (format(r['amount'], ',.10g'), lookup.CODES.get(r['cur'], r['cur']).replace(' Orb', '')), sell=sell, gain=sell - buy,
                age=r.get('at') and now - r['at'], when=look['when'], query=s['query'], league=look['league'], at=r.get('at'), total=s['total'], odd=buy < sell * .4, kind=what, on=s['on'][:3], sold=sold)


def mark(d):
    """Names one listing. The same item for another price, or put up again, is a new one."""
    return '|'.join((d['name'], d['sub'], d['text'], str(int(d.get('at') or 0))))


def sound(k):
    """The deals you opened in the last two days, from the saved file: {mark: when}. Anything odd is dropped."""
    now = time.time()
    return {a: t for a, t in k.items() if isinstance(t, (int, float)) and not isinstance(t, bool) and now - 2 * 86400 < t <= now + 60} if isinstance(k, dict) else {}


class Finder:
    def __init__(self, opened=None):
        self.opened = sound(opened)          # {mark: when you opened it}
        self.todo, self.now, self.found, self.done, self.of, self.error, self.budget, self.fails, self.ran, self.pool, self.looker = [], None, [], {}, 0, '', 0, 0, 0, {}, None
        self.kind, self.cur, self.slot, self.dem, self.based = 'all', 'any', 0, None, {}          # based = {base: when it was searched}

    @property
    def on(self): return bool(self.todo or self.now)

    def open(self, d): self.opened[mark(d)] = time.time()

    def been(self, d): return self.opened.get(mark(d))

    def shown(self):
        """The finds that fit what you picked."""
        name = {'divine': ' Divine', 'chaos': ' Chaos', 'exalted': ' Exalted'}.get(self.cur, '')
        return [d for d in self.found if d['text'].endswith(name) and self.kind in ('all', d.get('kind', 'unique'))]

    def start(self, market, budget, slot, kind='all', cur='any', dem=None):
        self.stop(); self.dem = dem if dem and dem.ready() else None; self.based = {b: t for b, t in self.based.items() if time.time() - t < AGAIN}; self.error, self.fails, self.budget, self.pool, self.slot = '', 0, budget, {}, slot
        self.kind, self.cur = kind if kind in KINDS else 'all', cur if cur in MONEY else 'any'
        self.found = [d for d in self.found if time.time() - d['when'] < 3600 and d['buy'] <= budget]          # older ones are most likely gone
        self.done = {k: t for k, t in self.done.items() if time.time() - t < 86400}
        every = candidates(market, budget, slot, self.done, self.dem) if self.kind in ('all', 'unique') else []
        for l in every: self.pool.setdefault(l['name'], []).append(l)
        self.todo = scans(self.kind, self.cur, market, budget, max(slot, 10 / market.rates['exalted']), self.dem, self.based) if every or self.kind != 'unique' else []
        if self.todo: self.todo += every[:BATCH if self.kind == 'unique' else BATCH // 3]
        self.of = len(self.todo)
        if not self.todo: self.error = 'That budget is too small for this. Try a bigger one.'

    def stop(self):
        if self.now and self.looker: self.looker.line[:] = [i for i in self.looker.line if i is not self.now[0]]          # one not sent yet need not go
        self.todo, self.now = [], None

    def scanning(self): return (self.now[0].get('scan'), self.now[0].get('base')) if self.now and self.now[0].get('scan') else None

    def first(self, new):
        """Check these next."""
        rest = [t for t in self.todo if not any(t is l for l in new)]; self.of += len(new) - (len(self.todo) - len(rest)); self.todo = new + rest

    def keep(self, key, d):
        self.found = [x for x in self.found if (x['name'], x['sub']) != key]
        if d: self.found = sorted(self.found + [d], key=lambda d: -d['gain'])

    def tick(self, looker, market, now):
        """Call often. True when something on screen changed."""
        if not self.on: return False
        self.looker = looker
        if self.now:
            it, line = self.now
            if looker.busy(it): return False
            self.now = None
            if it.get('look_error'):
                self.fails += 1
                if self.fails > 1 or 'log in' in it['look_error'] or 'slow down' in it['look_error'] or 'trade site' in it['look_error'] and ' about ' in it['look_error']: self.error = it['look_error']; self.stop()
                return True
            self.ran = now
            if it.get('scan'):          # a broad search: check what looked too cheap right away
                if not it.get('look'): return True
                if it.get('base'): self.based[it['base']] = now
                if it['scan'] == 'unique': self.first([l for l in hopeful(it, self.pool, market, self.budget, self.dem) if now - self.done.get((l['name'], l['baseType']), 0) > 60])
                else: self.first(promising(it, market, self.budget, self.slot, self.done, self.cur))
            elif line: key = line['name'], line['baseType']; self.done[key] = now; d = deal(it, line, market, self.budget, now, self.cur); self.keep(key, d and {**d, 'users': self.dem.classes(line['name']) if self.dem else None})
            else:
                self.done[it['names'][0], it['offer'].get('at')] = now; d = flip(it, market, self.budget, self.slot, now, self.cur, self.dem)
                if d: self.keep((d['name'], d['sub']), d)
            return True
        if not looker.now and not looker.line:
            w = looker.pace.below(now, SHARE)
            if looker.pace.wait(now) > 90: self.error = lookup.paused(looker.pace, now); self.stop(); return True
            if w: self.error = 'Paused, so there are searches left for items you check yourself: the trade site only allows so many every 3 hours. Deals can go on at about %s.' % time.strftime('%I:%M %p', time.localtime(now + w)).lstrip('0'); self.stop(); return True
        if looker.now or looker.line or sum(now - t < 60 for t in looker.pace.sent) >= BUSY or sum(now - t < 300 for t in looker.pace.sent) >= LONG or looker.pace.wait(now): return False       # your own items go first
        it = self.todo.pop(0); line = None
        if 'steps' not in it: line = it; it = {**E.parse('Item Class: Unique\nRarity: Unique\n%s\n%s\n--------\nItem Level: 82' % (line['name'], line['baseType'])), 'fresh': True}
        if looker.ask(it, False): self.now = it, line
        return True
