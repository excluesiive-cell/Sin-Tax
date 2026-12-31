"""Turns a price into a plan: sell fast or for the most, when to lower it, and a warning when a cheap price may be wrong."""
import re, time
import brain, engine as E

QUICK, ENOUGH = 2 * 3600, 5         # sold within this = priced too low; sales needed before that says anything
MODES = ('fast', 'max')


def ranged(item, market):
    """[(roll, lowest, highest)] for each number that varies, from the copied text, or else from the market's own list of this unique."""
    got = [(float(a), float(b), float(c)) for a, b, c in brain.SPOT.findall(item['text']) if c and b != c]
    if got or not market or len(item['names']) < 2: return got
    have = {}
    for l, k in item['mods']:
        if k == 'explicit': have.setdefault(E.template(l), E.numbers(l))
    for line in market.stash:
        if line['name'] != item['names'][0]: continue
        out = []
        for m in line.get('explicitModifiers') or []:
            for t in E.clean(m['text']).split('\n'):
                span = []
                def sub(x): span.append((float(x[1]), float(x[2])) if x[1] is not None else (float(x[0]),) * 2); return '#'
                v = have.get(re.sub(r'\+?\((' + E.NUM + r')-(' + E.NUM + r')\)|' + E.NUM, sub, t.strip()))
                if v and len(v) == len(span): out += [(x, a, b) for x, (a, b) in zip(v, span) if a != b]
        if len(out) > len(got): got = out
    return got


def signs(item, market=None):
    """What makes this unique better than the ones the usual price is for: [(words, how strongly)]"""
    if item['rarity'] != 'Unique' or item['unid']: return []
    out, spans = [], [(v, *sorted((a, b))) for v, a, b in ranged(item, market)]
    best = [max(0, min(1, (v - a) / (b - a))) for v, a, b in spans]
    if any(v > b + .001 for v, _, b in spans): out.append(('a roll above its normal range', 2))
    if len(best) >= 2 and sum(best) / len(best) >= .85: out.append(('nearly perfect rolls', 1))
    if any(k == 'enchant' for _, k in item['mods']): out.append(('an extra corrupted stat' if item['corrupted'] else 'an enchant', 1))
    if item['sockets'] >= 3: out.append(('extra sockets', 1))
    if item['quality'] > 20: out.append(('high quality', 1))
    return list(dict.fromkeys(out))


def eager(sales, now=None):
    """Most of your listed items gone within two hours? Then you ask too little. -> how much more to ask"""
    now = now or time.time()
    took = [x['sold'] - x['listed'] for x in sales if x.get('listed') and not x.get('lucky') and now - x['sold'] < 14 * 86400][-20:]
    share = len(took) >= ENOUGH and sum(t < QUICK for t in took) / len(took)
    return 1.15 if share and share >= .8 else 1.08 if share and share >= .6 else 1.0


def drops(ask, floor, step, market, n=3):
    """The next few prices, without repeating one that rounds the same."""
    out = [market.price(ask, True)]; v = ask
    for _ in range(n * 2):
        v = max(v * step, floor); s = market.price(v, v > floor)
        if s not in out: out.append(s)
        if v <= floor or len(out) > n: break
    return out


def improve(res, item, market, sales, now=None):
    """The last word on an item that can be sold."""
    if res['verdict'] not in (E.SELL, E.LOOK, E.BARGAIN, E.BREAK) or res['verdict'] == E.LOOK and not res['ask']: return res
    exalt = 1 / market.rates['exalted']; usual = res['ask'] or 0; found = signs(item, market); res = {**res, 'usual': usual}
    if found and res.get('step') != .5 and not res.get('past'):
        # live listings were already searched by its best rolls, so only what that search can't see counts in full
        times = (2 if any('roll' not in w for w, _ in found) else 1.5) if res.get('live') else 4 if sum(w for _, w in found) >= 2 else 2
        going = max(res.get('plain') or res['value'] or usual, exalt)
        if not res.get('live'): times = min(times, 1.3 if going >= 20 else 1.6 if going >= 5 else 9)          # doubling a fortune on a guess only means it never sells
        high = max(going * times, usual if res.get('raised') else 0, 20 * exalt if times == 4 else 0)
        floor = max(res['floor'] or 0, going * .8, exalt)
        res.update(verdict=E.LOOK, title='TRY ' + market.price(high, True), ask=high, floor=floor, step=.6, value=None, base=None, risky=True, usual=usual or going,
                   why=['Could be worth a lot more than usual: it has %s.' % ' and '.join(w for w, _ in found[:2]),
                        'Ordinary ones go for about %s. Check the trade site before you sell it cheap.' % market.price(going)] + [w for w in res['why'] if res.get('raised') and re.match('It has level', w)])
    if res['verdict'] in (E.BREAK, E.BARGAIN): return res
    ask, floor = res['ask'], res['floor'] or 0; hot = eager(sales, now); own = item.get('look')
    top = own and res.get('live') and _next(item, market, ask)
    if hot > 1 and not res.get('risky'): ask *= hot; res['why'] = res['why'] + ['Your items have been selling within two hours, so I ask %d%% more.' % round(hot * 100 - 100)]
    if floor: floor = max(floor, E.least(market))
    low = max(floor, ask * (.6 if res.get('risky') else .85), E.least(market))
    high = max(ask * 1.15, min(top or 0, ask * 1.5)); mode = item.get('mode')
    res['fast'], res['max'] = min(low, ask), high
    pick = {'fast': res['fast'], 'max': high}.get(mode, ask)
    step = res.get('step') or (.95 if (res['base'] or 1) <= .05 else .9 if res['verdict'] == E.SELL else .7)
    if res.get('past') and floor and pick > floor * 3: step = .5
    if mode == 'max' and step > .85: step = .87                       # comes down a little quicker from up there
    if pick != res['ask']: res['title'] = ('TRY ' if res['verdict'] == E.LOOK else 'SELL FOR ') + market.price(pick, True)
    way = drops(pick, max(floor, E.least(market)), step, market)
    why = [w for w in res['why'] if not re.match(r'Not sold after a day\?|Do not go below|Start here, then lower', w)]
    if mode in MODES:
        why = [re.sub(r' ?(This is about \d+% under, to sell faster\.|Yours (is a bit better|has good rolls|has \S+( \S+)? rolls).*)$', '', w) for w in why]
        why = ['You picked %s.' % ('a fast sale, so I ask less' if mode == 'fast' else 'the most profit, so it may take longer')] + [w for w in why if w]
    if len(way) > 1: why.append('%s it does not sell: %s.' % ('Every 12 hours' if mode == 'fast' else 'Each day', ', then '.join(way[1:])))
    if floor: why.append('Do not go below %s.' % market.price(floor))
    if floor: res['floor'] = floor
    res.update(ask=pick, step=step, why=why, hours=12 if mode == 'fast' else 24); return res


def hint(res, item, market, now=None):
    """Next to the price: start above what others ask, or go under them? -> (1 up / -1 down / 0 same, words, second line) or None."""
    import lookup
    Q = lambda v: market.price(v, True); t = item.get('track')
    if t:                                       # already in the shop: only when it is time to change it
        new = res.get('new')
        return None if not new else (1, 'Go higher', 'now ' + t['text']) if new > t['ask'] else (-1, 'Go lower', 'now ' + t['text'])
    if not res.get('ask') or not res.get('live'): return None        # nothing real to compare with yet
    r = lookup.read(item['look'], item, market, now); going = r and (r['value'] or r['few'] and r['few'][0])
    if not going: return None
    unit = Q(res['ask']).split()[-1]; rate = {'Divine': 1, 'Chaos': market.rates['chaos'], 'Exalted': market.rates['exalted']}.get(unit)
    n = going * rate if rate else 0            # in the same currency as the price it stands next to
    others = 'they ask ' + ('%s %s' % (format(round(n) if n >= 10 else round(n, 1), ',.10g'), unit) if n >= .1 else Q(going))
    if Q(res['ask']) == Q(going) or .97 < res['ask'] / going < 1.05: return 0, 'Same as others', ''
    return (1, 'Start above others', others) if res['ask'] > going else (-1, 'Start below others', others)


def _next(item, market, ask):
    """Just under the priciest of the cheapest ten like it: still on the first page buyers see."""
    import lookup
    r = lookup.read(item['look'], item, market)
    return r['got'][min(7, len(r['got']) - 1)][0] * .98 if r and r['close'] and len(r['got']) >= 5 else None
