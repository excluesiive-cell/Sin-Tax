"""Price alerts: remembers what things cost when you started watching, and says when that changes a lot."""
import time

UP, DOWN, KEEP = .15, .10, 7 * 86400        # how big a change counts; a stack you copied is watched this long
MONEY = 'Divine Orb'                        # everything is counted in these, so its own price never moves


def key(x): return x['name'] if x['vol'] is not None else '%s|%s' % (x['name'], x['sub'])


def sound(w):
    """Only whole entries from the saved file."""
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    return {k: v for k, v in w.items() if isinstance(v, dict) and num(v.get('price')) and v['price'] > 0 and num(v.get('when'))
            and (v.get('news') is None or isinstance(v['news'], dict) and num(v['news'].get('pct')) and num(v['news'].get('when')))} if isinstance(w, dict) else {}


def add(watch, x, held=0, now=None):
    now = now or time.time(); k = key(x)
    if k == MONEY: return
    w = watch.setdefault(k, {'price': x['price'], 'when': now, 'own': not held, 'news': None, 'hit': 0})
    if held: w['held'], w['copied'] = held, now


def check(watch, catalog, now=None):
    """After every price refresh. A change has to show twice in a row, so one odd price says nothing. -> [(name, news)]"""
    now = now or time.time(); out = []; by = {key(x): x for x in catalog}
    for k in [k for k, w in watch.items() if not w.get('own') and now - (w.get('copied') or w['when']) > KEEP]: del watch[k]
    for k, w in watch.items():
        x = by.get(k)
        if not x or x['note']: continue                 # gone, or too rarely traded to trust
        pct = x['price'] / w['price'] - 1; hit = 1 if pct >= UP else -1 if pct <= -DOWN else 0
        if hit and hit == w.get('hit'):
            w['news'] = {'pct': pct, 'when': now, 'seen': False}; w.update(price=x['price'], hit=0); out.append((x['name'], w))
        else: w['hit'] = hit
    return out


def words(name, w):
    pct = round(abs(w['news']['pct']) * 100); up = w['news']['pct'] > 0; n = w.get('held')
    return '%s %s %d%%.%s' % (name, 'is up' if up else 'fell', pct, '' if not n else ' Good time to sell yours.' if up else ' Sell yours soon if you are not using it.')
