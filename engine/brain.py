"""Prices gear from its stats. Every mod is graded against the best roll that base can get, weighted by how much
buyers usually want it in that slot, then combined. The weights and the price curve are estimates, not market data;
calibrate() pulls them toward what the owner's own rares really sold for."""
import itertools, json, math, os, re, statistics, time
import engine as E

_data = _runes = None
_side = {}
LEARN = 5       # own sales with known stats needed before they move the estimates


def data():
    global _data
    if _data is None:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stats.json'), encoding='utf-8') as f: d = json.load(f)
        mods = {}
        for t, rows in d['mods'].items(): mods.setdefault(t.lower(), []).extend(rows)
        _side.update(d.get('side', {}))
        _data = mods, d['bases'], sorted(d['bases'], key=len, reverse=True)
    return _data


SOCKET = {      # which rune effects apply to which gear
    'weapon.wand': ('Wand or Staff', 'Wand', 'Caster Weapon'), 'weapon.staff': ('Wand or Staff', 'Staff', 'Caster Weapon'), 'weapon.sceptre': ('Sceptre',),
    'armour.chest': ('Armour', 'Body Armour'), 'armour.helmet': ('Armour', 'Helmet'), 'armour.gloves': ('Armour', 'Gloves'), 'armour.boots': ('Armour', 'Boots'),
    'armour.shield': ('Armour', 'Shield'), 'armour.buckler': ('Armour', 'Buckler', 'Shield'), 'armour.focus': ('Armour', 'Focus')}


def rune_value(item, market):
    """What the socketed runes would cost to buy. -> (divine, names); the cheapest set that adds up to each line."""
    global _runes
    if _runes is None:
        data()
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stats.json'), encoding='utf-8') as f: _runes = json.load(f)['runes']
    cat = E.CATEGORY.get(item['class'], ''); groups = SOCKET.get(cat, ('Martial Weapon',) if cat.startswith('weapon') else ())
    if cat.startswith('weapon'): groups += ('Martial Weapon Wand or Staff', 'Martial Or Caster Weapon')
    total, names, room = 0.0, [], max(1, min(item['sockets'], 6))
    for line, kind in item['mods']:
        n = E.numbers(line)
        if kind != 'rune' or not n: continue
        t, v = E.template(line).lower(), sum(n) / len(n)
        fits = [(market.stack[r][0], r, x) for g in groups + ('All',) for r, tt, x in _runes.get(g, ()) if tt == t and r in market.stack and x > 0]
        best = None
        for size in range(1, room + 1):
            if len(fits) > 12 and size > 2: break
            for combo in itertools.combinations_with_replacement(fits, size):
                if abs(sum(c[2] for c in combo) - v) < .011 * size:
                    cost = sum(c[0] for c in combo)
                    if best is None or cost < best[0]: best = cost, [c[1] for c in combo]
        if best: total += best[0]; names += best[1]
    return total, names


def base_of(item):
    _, bases, by_len = data()
    if item['names'][-1] in bases: return item['names'][-1]
    return next((b for b in by_len if b in item['names'][-1]), None)      # magic names wrap the base


def grade(line, tags):
    """0 = worst possible roll, 1 = best possible roll on this base, None = not a known mod for it."""
    n = E.numbers(line)
    if not n: return None
    v, tiers = abs(sum(n) / len(n)), set()
    for lo, hi, spawn in data()[0].get(E.template(line).lower(), ()):
        first = next((s for s in spawn if s.lstrip('-') in tags), '-')
        if first[0] != '-': tiers.add((abs(lo), abs(hi)))
    if not tiers: return None
    tiers = sorted((min(a, b), max(a, b)) for a, b in tiers); top = tiers[-1][1]
    if v >= top: return 1.0
    under = [k for k, (lo, _) in enumerate(tiers) if lo <= v]
    if not under: return 0.0
    k = under[-1]; lo, hi = tiers[k]
    return (k + (min(1, (v - lo) / (hi - lo)) if hi > lo else 1)) / len(tiers)


ANY = 'any'
WANT = [        # (stat, {slot: weight}); first match wins. 3+ sells an item by itself, under 0.5 hardly matters
    (r'# to level of all .*skills', {'amulet': 4, 'weapon': 4, 'gloves': 3.5, 'helmet': 1.5, 'quiver': 2, ANY: 3}),
    (r'#% increased movement speed$', {'boots': 3.5, ANY: .6}),
    (r'# to spirit$', {'chest': 1.6, ANY: 2.5}), (r'#% increased spirit$', {ANY: 2.5}),
    (r'# to maximum life$', {'weapon': .6, ANY: 2.4}), (r'#% increased maximum life$', {ANY: 3}),
    (r'# to maximum energy shield$', {ANY: 2.2}),
    (r'#% increased (maximum )?energy shield$', {'jewel': 1.6, ANY: 2.2}),
    (r'#% increased (armour|evasion rating|evasion)( and energy shield)?$', {'jewel': 1, ANY: 1.5}),
    (r'#% increased armour(, | and )evasion.*$', {ANY: 1.4}),
    (r'#% to all elemental resistances$', {ANY: 2.2}), (r'#% to all maximum .*resistances$', {ANY: 3}), (r'#% to maximum .* resistance$', {ANY: 2}),
    (r'#% to chaos resistance$', {ANY: 1.7}), (r'#% to (fire|cold|lightning) resistance$', {ANY: 1.2}),
    (r'#% to .* and chaos resistances$', {ANY: 1.8}),
    (r'#% of armour also applies to elemental damage$', {ANY: 1.8}), (r'gain deflection rating equal to #% of evasion rating$', {ANY: 1.4}),
    (r'#% increased rarity of items found$', {ANY: 2.3}),
    (r'gain #% of (elemental |physical )?damage as extra', {ANY: 3}),
    (r'(gain )?#% of .*damage.* extra', {ANY: 2.8}),
    (r'#% increased (global )?physical damage$', {'weapon': 3.2, ANY: 1.2}),
    (r'adds # to # physical damage$', {'weapon': 2.8, ANY: 1.8}),
    (r'adds # to # (fire|cold|lightning|chaos) damage$', {'weapon': 1.8, ANY: 1.4}),
    (r'adds # to # .*damage to attacks$', {'gloves': 1.6, ANY: 1.5}),
    (r'#% increased attack speed$', {'weapon': 2.4, 'quiver': 1, 'jewel': 1.8, ANY: 2.5}),
    (r'#% increased cast speed$', {ANY: 2.2}),
    (r'#% (more|increased) spell damage$', {'weapon': 2.5, ANY: 1.4}),
    (r'#% increased (fire|cold|lightning|chaos|elemental) damage$', {'weapon': 1.8, ANY: 1.1}),
    (r'#% increased (projectile|attack|melee) damage$', {ANY: 1.1}),
    (r'.*damage with bow skills$|#% increased damage with bows?$', {ANY: 1.8}),
    (r'#%? ?(to|increased) .*critical hit chance.*$', {ANY: 1.8}), (r'#% (to|increased) .*critical (damage bonus|spell damage bonus).*$', {ANY: 2}),
    (r'.*(additional arrow|additional projectile).*', {ANY: 3.5}),
    (r'minions (deal|have) #%.*(damage|life|speed|resistances)$', {ANY: 1.4}),
    (r'allies in your presence .*', {ANY: 1.8}),
    (r'#% increased (area of effect|cooldown recovery rate|skill effect duration|magnitude.*)$', {ANY: 1.1}),
    (r'damage penetrates #% .*', {ANY: 1.3}),
    (r'# to all attributes$', {ANY: 1}), (r'# to (strength|dexterity|intelligence)$', {ANY: .5}),
    (r'# to maximum mana$', {ANY: .9}), (r'#% increased mana regeneration rate$', {ANY: .8}),
    (r'# life regeneration per second$', {ANY: .6}), (r'leech .*', {ANY: .7}),
    (r'# to (armour|evasion rating)$', {ANY: .6}), (r'# to accuracy rating$', {ANY: .6}),
]
WANT = [(re.compile(p, re.I), w) for p, w in WANT]


def slot_of(item):
    c = E.CATEGORY.get(item['class'], '')
    return 'weapon' if c.startswith('weapon') else c.split('.')[-1]


def read(item):
    """Every line that counts: [(line, grade, worth)], best first."""
    base = base_of(item); slot = slot_of(item)
    if not base: return []
    tags, out = set(data()[1][base]), []
    for line, kind in item['mods']:
        if kind in ('implicit', 'rune', 'enchant'): continue
        t = E.template(line); want = .3
        for p, w in WANT:
            if p.match(t): want = w.get(slot, w[ANY]); break
        g = grade(line, tags)
        if g is None:
            if want < .5: continue
            g = .5          # a wanted mod the list does not know for this base: call it average
        out.append((line, g, want * g ** 1.5))
    return sorted(out, key=lambda x: -x[2])


def score(item):
    rows, slot = read(item), slot_of(item)
    if not rows: return 0.0, rows, []
    total, notes = sum(w for *_, w in rows), []
    text = ' | '.join(l for l, *_ in rows).lower(); has = lambda w: w in text
    strong = lambda pat: any(g >= .6 and re.search(pat, l, re.I) for l, g, _ in rows)
    if item['rarity'] == 'Rare':
        if slot == 'boots' and not has('movement speed'): total *= .7; notes.append('No movement speed, which hurts boots a lot.')
        elif slot in ('chest', 'helmet', 'gloves', 'boots', 'belt') and not has('maximum life') and not has('energy shield'):
            total *= .75; notes.append('No life or energy shield, so fewer builds want it.')
    res = sum(E.numbers(l)[0] * (3 if 'all elemental' in l.lower() else 1) for l, *_ in rows if re.search(r'(resistance|resistances)$', l, re.I) and 'maximum' not in l.lower())
    if res >= 100: total += .8; notes.append('%d%% total resistance.' % res)
    if slot == 'weapon':
        if strong(r'^\d+% increased physical damage') and strong(r'^adds .* physical damage$'): total += 1.5; notes.append('Strong physical damage from two mods.')
        if strong(r'level of all') and strong(r'% increased .*(spell|fire|cold|lightning|chaos) damage'): total += 1.2; notes.append('Skill levels and damage together.')
    if strong(r'critical hit chance') and strong(r'critical .*damage bonus'): total += .7; notes.append('Crit chance and crit damage together.')
    if slot == 'jewel': total *= 1.35       # fewer mods fit on a jewel
    if item['sockets'] >= 3 or item['sockets'] >= 2 and slot in ('helmet', 'gloves', 'boots'): total += .4
    return total, rows, notes


# Instant-buyout rares with AT LEAST these numbers were listed for about this much (roughly the 5th cheapest, in divine).
# MS move speed, L life, SP spirit, RA rarity, RES total elemental resistance, AS/CS attack/cast speed, MSD more spell damage, ISP % spirit,
# CH chaos resistance, AE armour applies to elemental damage, DF deflection from evasion, PA added physical attack damage,
# LV/LVM/LVP/LVS levels of spell/minion/projectile/melee skills, CD crit damage, BOW bow damage, XP extra projectile chance,
# ES/AR/EV the item's own defence, GOOD number of decent mods buyers want
# They live in rare_prices.json, which the weekly update rewrites. load_prices() picks a new file up without a restart.
SEEN, DPS, MAPS, CHARMS, CHECKED = {}, {}, [], [], ''
FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rare_prices.json')
_stamp = None
try: os.replace(FILE + '.new', FILE)      # prices that came with a new version wait here until the old one is closed
except OSError: pass


def load_prices():
    global SEEN, DPS, MAPS, CHARMS, CHECKED, _stamp
    try:
        stamp = os.stat(FILE).st_mtime_ns
        if stamp == _stamp: return
        with open(FILE, encoding='utf-8') as f: d = json.load(f)
        seen = {k: [(dict(n), float(p)) for n, p in v] for k, v in d['seen'].items()}
        speed = {k: [(float(x), float(p)) for x, p in v] for k, v in d['dps'].items()}
        maps, charms = ([(dict(n), float(p)) for n, p in d.get(k, [])] for k in ('maps', 'charms'))
        day = time.strptime(d['checked'], '%Y-%m-%d')
    except (OSError, ValueError, KeyError, TypeError):
        if SEEN: return         # a half-written or broken file: stay with the prices already loaded
        raise
    # a map with more on it, or a higher tier, never costs less: so a plainer one can't cost more
    fits = lambda big, small: all(big.get(k, 0) >= v for k, v in small.items())
    MAPS = [(n, min(p for m, p in maps if fits(m, n))) for n, _ in maps]
    SEEN, DPS, CHARMS, CHECKED, _stamp = seen, speed, charms, d['checked'], stamp
    _steep.clear()


def checked_on():
    d = time.strptime(CHECKED, '%Y-%m-%d')
    return time.strftime('%b ', d) + str(d.tm_mday)


def days_old(): return int((time.time() - time.mktime(time.strptime(CHECKED, '%Y-%m-%d'))) // 86400)


# jewels: which stats are on it matters far more than how many. code -> (the mod, how much a point of it counts)
JEWEL = {'JAS': ('#% increased attack speed', .5), 'JCS': ('#% increased cast speed', .5), 'JCD': ('#% increased critical damage bonus', .1), 'JBW': ('#% increased damage with bows', .15),
         'JPJ': ('#% increased projectile damage', .15), 'JED': ('#% increased elemental damage', .15), 'JLD': ('#% increased lightning damage', .15), 'JCO': ('#% increased cold damage', .15),
         'JCH': ('#% increased chaos damage', .15), 'JSD': ('#% increased spell damage', .15), 'JML': ('#% increased melee damage', .15), 'JES': ('#% increased maximum energy shield', .1),
         'JMD': ('minions deal #% increased damage', .15), 'JMA': ('minions have #% increased attack and cast speed', .5)}
JLINE = {v[0]: k for k, v in JEWEL.items()}


# how fast the price moves per unit of each number (log scale)
RATE = {'MS': .16, 'L': .022, 'SP': .05, 'RA': .15, 'RES': .035, 'AS': .12, 'CS': .06, 'MSD': .04, 'ISP': .06, 'LV': 2.0, 'LVM': 1.6, 'LVP': 1.6, 'LVS': 1.6,
        'BOW': .03, 'XP': .04, 'CC': .05, 'CD': .05, 'ES': .02, 'AR': .0013, 'EV': .0013, 'GOOD': 1.8, 'CH': .1, 'AE': .06, 'DF': .06, 'PA': .06}
JUNK = .0015        # a rare with nothing going for it


def kind_of(item): return E.CATEGORY.get(item['class'], '').split('.')[-1]


def polish(item):
    """The trade site compares weapons and armour as if they had 20% quality, unless they are corrupted. -> what to multiply by"""
    q = item.get('quality', 0)
    return 1.2 / (1 + q / 100) if q < 20 and not item.get('corrupted') else 1.0


def feats(item, rows):
    f, res = {}, 0.0
    def add(k, v): f[k] = f.get(k, 0) + v
    for line, kind in item['mods']:
        n = E.numbers(line); t = E.template(line).lower()
        if not n: continue
        v = n[0]
        if re.match(r'#% to all elemental resistances$', t): res += 3 * v
        elif re.match(r'#% to (fire|cold|lightning) and (fire|cold|lightning) resistances$', t): res += 2 * v
        elif re.match(r'#% to (fire|cold|lightning)( and chaos)? resistances?$', t): res += v
        if kind in ('implicit', 'rune', 'enchant'): continue
        if item['class'] == 'Jewels':
            if t in JLINE: add(JLINE[t], v)
            continue
        lvl = re.match(r'# to level of all (.*?) ?skills', t)
        if lvl:
            w = lvl[1]
            if w in ('', 'spell'): add('LV', v)
            elif 'spell' in w: add('LV', v * .75)      # one element only: fewer buyers
            if w in ('', 'minion'): add('LVM', v)
            if w in ('', 'projectile'): add('LVP', v)
            if w in ('', 'melee'): add('LVS', v)
            continue
        if re.match(r'#% to .*chaos resistances?$', t): add('CH', v); continue
        if re.match(r'adds # to # physical damage to attacks$', t): add('PA', sum(n) / 2); continue
        for k, pat in (('AE', r'#% of armour also applies to elemental damage$'), ('DF', r'gain deflection rating equal to #% of evasion rating$'), ('MS', r'#% increased movement speed$'), ('L', r'# to maximum life$'), ('SP', r'# to spirit$'), ('ISP', r'#% increased spirit$'), ('RA', r'#% increased rarity of items found$'),
                       ('AS', r'#% increased attack speed$'), ('CS', r'#% increased cast speed$'), ('MSD', r'#% (more|increased) spell damage$'), ('BOW', r'#% increased damage with bow skills$'),
                       ('XP', r'bow attacks have #% surpassing'), ('CC', r'#% increased critical hit chance( for attacks| for spells)?$'), ('CD', r'#% increased critical (spell )?damage bonus')):
            if re.match(pat, t): add(k, v); break
    f['RES'] = res
    for k, name in (('ES', 'Energy Shield'), ('AR', 'Armour'), ('EV', 'Evasion Rating')):
        m = re.search(r'^%s: ([\d,]+)' % name, item['text'], re.M)
        if m: f[k] = float(m[1].replace(',', '')) * polish(item)
    f['GOOD'] = sum(1 for l, g, w in rows if g >= .3 and wanted(l, 'jewel') >= 1.1)
    return f


FEAT_LINE = [('MS', 'movement speed'), ('L', 'to maximum life'), ('SP', 'to spirit'), ('ISP', 'increased spirit'), ('RA', 'rarity of items'), ('RES', r'(fire|cold|lightning|elemental).* resistances?$'),
             ('AS', 'attack speed'), ('CS', 'cast speed'), ('MSD', 'spell damage$'), ('LV', 'level of all'), ('LVM', 'level of all'), ('LVP', 'level of all'), ('LVS', 'level of all'), ('BOW', 'bow skills'), ('XP', 'bow attacks have'),
             ('CH', 'chaos resistance'), ('AE', 'applies to elemental'), ('DF', 'deflection rating'), ('PA', 'physical damage to attacks'), ('CC', 'critical hit chance'), ('CD', 'damage bonus'), ('ES', 'energy shield'), ('AR', 'armour'), ('EV', 'evasion')] + [(k, re.escape(v[0][2:]) + '$' if v[0][0] == '#' else 'minions ' + v[0].split(' ')[1]) for k, v in JEWEL.items()]


ADD, CAP, MORE = .4, 2.8, .7        # how much other good stats on top raise the price; tuned on the real searches
SOFT = {'shield': .25, 'buckler': .25}      # extra stats hardly raise the price here
_steep = {}


def rate(k, kind): return JEWEL[k][1] if k in JEWEL else RATE.get(k, .05) * (.65 if k == 'ES' and kind == 'chest' else 4 if k == 'AR' and kind == 'shield' else 1)


def steep(kind, i):
    """How hard falling short of search i must count, so it never prices the cheaper searches above what they really cost."""
    if (kind, i) not in _steep:
        need, price = SEEN[kind][i]; k = 1.15
        for other, cheap in SEEN[kind]:
            gap = over = 0.0
            for f, v in need.items():
                d = other.get(f, 0) - v
                if d < 0: gap -= d * rate(f, kind)
                else: over += d * rate(f, kind) * MORE
            if cheap < price and gap > .2: k = max(k, (math.log(price / cheap) + over) / gap)
        _steep[kind, i] = min(k, 6)
    return _steep[kind, i]


def near(item, rows, kind):
    """Best of all the real searches: start at its price, take off for what this item lacks, add for what it has on top. -> (log price, extra)"""
    f, best = feats(item, rows), None
    for i, (need, price) in enumerate(SEEN[kind] + [({}, JUNK)]):
        lp, extra, k_short = math.log(price), 0.0, steep(kind, i) if need else 1
        for k, v in need.items():
            gap = f.get(k, 0) - v; r = rate(k, kind)
            if gap < 0: lp += gap * r * k_short
            else: extra += gap * r * MORE
        covered = [p for k, p in FEAT_LINE if k in need]
        if 'GOOD' in need: extra += sum(max(0, g - .6) for _, g, _ in rows) * .5
        else: extra += ADD * sum(w for l, g, w in rows if w >= .3 and not any(re.search(p, l, re.I) for p in covered))
        extra = min(extra, CAP) * SOFT.get(kind, 1)
        if best is None or lp + extra > best[0]: best = lp + extra, extra
    return best


def wanted(line, slot):
    t = E.template(line)
    return next((w.get(slot, w[ANY]) for p, w in WANT if p.match(t)), .3)


def follow_curve(pts, x, slope):
    if x <= pts[0][0]: return pts[0][1] - (pts[0][0] - x) * slope
    for (a, pa), (b, pb) in zip(pts, pts[1:]):
        if x <= b: return pa + (pb - pa) * (x - a) / (b - a)
    return pts[-1][1] + (x - pts[-1][0]) * slope


def dps(item):
    """(physical, elemental) damage per second from the item's own numbers."""
    t = item['text']; aps = re.search(r'^Attacks per Second: ([\d.]+)', t, re.M)
    if not aps: return None
    def line(name):
        m = re.search(r'^%s: (.+)$' % name, t, re.M)
        return sum((float(a) + float(b)) / 2 for a, b in re.findall(r'(\d+)-(\d+)', m[1])) if m else 0
    ele = sum(line(n) for n in ('Elemental Damage', 'Fire Damage', 'Cold Damage', 'Lightning Damage', 'Chaos Damage'))
    return line('Physical Damage') * float(aps[1]) * polish(item), ele * float(aps[1])


def checked(item):
    """Were real listings looked at for this kind of item?"""
    load_prices()
    return kind_of(item) in SEEN or kind_of(item) in DPS and dps(item) is not None


def estimate(item, rates):
    """-> (divine, rows, notes)"""
    load_prices()
    s, rows, notes = score(item); kind = kind_of(item)
    if kind in SEEN:
        lp, extra = near(item, rows, kind)
        if lp > math.log(.3): notes = [n for n in notes if not n.startswith('No life')]
        if extra >= 1.6 and lp > math.log(.3): notes.append('Better than the ones I checked, so this price is a stretch.')
    elif slot_of(item) == 'weapon' and dps(item):
        d = dps(item); two = kind.startswith('two') or kind == 'talisman'
        pts = [(x / 100, math.log(p)) for x, p in DPS.get(kind) or [(500 if two else 350, .042)]]
        total = (d[0] + d[1] * (1.3 if kind == 'bow' else .6)) / 100
        lp = follow_curve(pts, total, 2.2 if total < pts[0][0] else 1.8)
        notes = ['%d physical%s damage per second.' % (d[0], ' and %d elemental' % d[1] if d[1] >= 1 else '')]
        if kind == 'bow' and d[1] > d[0]: notes.append('Elemental bows sell for more, but I only checked a few.')
        if any(re.search(r'level of all .*skills', l, re.I) and E.numbers(l)[0] >= 4 for l, *_ in rows): lp += .7; notes.append('High skill levels raise it.')
        if total > pts[-1][0] + .5: notes.append('Better than the ones I checked, so this price is a stretch.')
    else: lp = math.log(JUNK) + s * .5
    if polish(item) > 1 and (slot_of(item) == 'weapon' and (dps(item) or (0,))[0] or re.search(r'^(Energy Shield|Armour|Evasion Rating): ', item['text'], re.M)):
        notes.append('Counted at 20% quality, like the trade site does.')
    return min(max(math.exp(lp), .0005), 100), rows, notes


def calibrate(sales, rates):
    """How far the owner's real rare sales land from the estimate. -> (multiplier, sales used)"""
    off = []
    for x in sales:
        it = E.parse(x['item']) if x.get('item') and not x.get('lucky') else None
        if it and it['rarity'] in ('Rare', 'Magic') and it['class'] in E.CATEGORY:
            guess = estimate(it, rates)[0]
            if guess > 0: off.append(math.log(x['ask'] / guess))
    off = off[-40:]
    if len(off) < LEARN: return 1.0, len(off)
    return math.exp(max(-2.0, min(2.0, statistics.median(off))) * len(off) / (len(off) + 5)), len(off)


def words(g): return 'perfect' if g >= .97 else 'great' if g >= .8 else 'good' if g >= .6 else 'average' if g >= .35 else 'low'


def price_gear(item, rates, sales):
    value, rows, notes = estimate(item, rates); mult, used = calibrate(sales, rates)
    lines = ['%s: %s stat' % (l, words(g)) for l, g, w in rows if w >= .25][:4]
    return value * mult, lines, notes, used


STATES = ('Twice Corrupted', 'Corrupted', 'Mirrored', 'Sanctified', 'Split', 'Synthesised Item', 'Unmodifiable', 'Unidentified')
SPOT = re.compile('(' + E.NUM + r')\((' + E.NUM + ')(?:-(' + E.NUM + r'))?\)')
WORSE = re.compile(r'(damage taken|attribute requirements|cost|delay)\b.*$|reduced (maximum|movement|attack|cast|armour|evasion|energy|spirit|damage|life|mana|all|global)', re.I)


def states(item):
    """What was done to the whole item, like Corrupted."""
    got = [s for s in STATES if re.search(r'^%s( \(Tier \d+\))?$' % s, item['text'], re.M)]
    return [s.replace(' Item', '') for s in got if not (s == 'Corrupted' and 'Twice Corrupted' in got)]


def spot(raw):
    """'+174(160-179) to maximum Life' -> where the roll sits: (0..1 or None, lowest, highest, note)"""
    hits = [(float(a), float(b), float(c or b)) for a, b, c in SPOT.findall(raw)]
    if not hits: return None, '', '', ''
    n = lambda v: format(v, 'g'); at = [(v - a) / (b - a) for v, a, b in hits if a != b]
    ends = [' to '.join(n(h[k]) for h in hits) for k in (1, 2)]
    if not at: return None, '', '', '' if all(v == a for v, a, _ in hits) else 'Usually ' + ends[0]
    g = sum(at) / len(at); note = 'Above the usual range' if max(at) > 1.001 else 'Below the usual range' if min(at) < -.001 else ''
    plain = SPOT.sub(r'\1', raw); g = max(0.0, min(1.0, g))
    if WORSE.search(plain) and not re.search('reduced .*(requirements|cost|taken)', plain, re.I): g, note = 1 - g, note and 'Outside the usual range'
    return g, ends[0], ends[1], note


def side_of(t, tags):
    s = _side.get(t)
    if isinstance(s, dict): s = next((v for k, v in s.items() if k in tags), None)
    return {'p': 'prefix', 's': 'suffix'}.get(s, 'other')


def ladder(line, tags):
    """Text copied without ranges: look the roll up. -> (tier, place in that tier 0..1 or None, lowest, highest, place among all tiers)"""
    n = E.numbers(line); tiers = set()
    for lo, hi, spawn in data()[0].get(E.template(line).lower(), ()) if n else ():
        first = next((s for s in spawn if s.lstrip('-') in tags), '-')
        if first[0] != '-': tiers.add((min(abs(lo), abs(hi)), max(abs(lo), abs(hi))))
    v = abs(sum(n) / len(n)) if n else 0; tiers = sorted(tiers); fit = [k for k, (lo, hi) in enumerate(tiers) if lo <= v <= hi]
    if not fit: return None
    k = fit[-1]; lo, hi = tiers[k]; f = lambda x: format(x, 'g')
    return len(tiers) - k, (v - lo) / (hi - lo) if hi > lo else None, f(lo), f(hi), (v - tiers[0][0]) / ((tiers[-1][1] - tiers[0][0]) or 1), f(tiers[0][0]), f(tiers[-1][1])


def details(item):
    """Every mod on the item, for showing: [{side, name, tier, kind, lines: [{text, at, lo, hi, word, note}]}]"""
    text = re.sub(r'\n-{4,}\nNote: .*', '', item['text']); base = base_of(item) if item['class'] in E.CATEGORY else None
    tags = set(data()[1][base]) if base else set(); full = '\n{ ' in text; out, cur, begun = [], None, False
    for sec in re.split(r'\n-{4,}\n?', text)[1:]:
        lines = [l.strip() for l in sec.split('\n') if l.strip()]; cur = None
        if lines and lines[0].startswith('Item Level'): begun = True; continue
        if not begun: continue
        for raw in lines:
            if raw.startswith('{'):
                m = re.match(r'\{ ([^"(—}]+)(?:"([^"]*)")?\s*(?:\(Tier: (\d+)\))?', raw); w = m[1] if m else ''
                kind = E.header_kind(raw)
                side = 'prefix' if 'Prefix' in w else 'suffix' if 'Suffix' in w else 'corruption' if 'Corruption' in w else kind if kind in ('implicit', 'enchant') else 'unique' if 'Unique' in w else 'other'
                cur = dict(side=side, name=m and m[2] or '', tier=int(m[3]) if m and m[3] else 0, kind=kind, lines=[]); out.append(cur); continue
            if raw.startswith('(') or re.sub(r' \(Tier \d+\)$', '', raw) in STATES or raw == 'Fractured Item': continue
            tag = re.search(r'\((added rune|implicit|rune|enchant|crafted|fractured|desecrated)\)$', raw); kind = tag[1].split(' ')[-1] if tag else ''
            raw = re.sub(r'\s*\((?:added )?[a-z]+\)$', '', raw).replace(' — Unscalable Value', ''); plain = SPOT.sub(r'\1', raw)
            hidden = re.match(r'Desecrated (Prefix|Suffix)$', raw); skill = raw.startswith('Grants Skill')
            at, lo, hi, note = spot(raw); what, up = 'roll', None
            t = E.template(plain).lower()
            if hidden: g = dict(side=hidden[1].lower(), name='', tier=0, kind='desecrated', lines=[]); out.append(g); plain = 'Not revealed yet'
            elif cur and not skill and kind not in ('rune', 'enchant', 'implicit'): g = cur; g['kind'] = g['kind'] or kind
            else:
                if full and not kind and not skill: continue        # flavour text
                if not full and not kind and not skill and not E.numbers(raw): continue
                side = 'skill' if skill else kind if kind in ('rune', 'enchant', 'implicit') else 'unique' if item['rarity'] == 'Unique' else side_of(t, tags)
                g = dict(side=side, name='', tier=0, kind=kind, lines=[]); out.append(g)
            if at is None and g['side'] in ('prefix', 'suffix', 'other') and tags and not hidden:
                up = ladder(plain, tags)
                if up:
                    if not full: g['tier'], at, lo, hi = up[0], up[1], up[2], up[3]
                    if at is None: at, lo, hi, what = up[4], up[5], up[6], 'tier'
            word = '' if at is None else ('Perfect roll' if at >= .999 and what == 'roll' else 'Top tier' if at >= .999 else ('High ' if at >= 2 / 3 else 'Mid ' if at >= 1 / 3 else 'Low ') + what)
            g['lines'].append(dict(text=plain, at=at, lo=lo, hi=hi, word=word, note=note))
    return [g for g in out if g['lines']]


def room(item):
    """How many prefixes, and suffixes, this item can have; None when unknown."""
    if item['class'] not in E.CATEGORY: return None
    return {'Magic': 1, 'Rare': 2 if item['class'] == 'Jewels' else 3}.get(item['rarity'])


def top_stats(item):
    """How many tier 1 and 2 prefixes and suffixes it has."""
    return sum(g['side'] in ('prefix', 'suffix') and 0 < g['tier'] <= 2 for g in details(item))


MAP_LINE = [('IR', 'Item Rarity', 'item rarity'), ('PK', 'Pack Size', 'pack size'), ('MR', 'Monster Rarity', 'monster rarity'), ('EF', 'Monster Effectiveness', 'monster effectiveness'),
            ('DR', 'Waystone Drop Chance', 'waystone drop chance')]


def map_stats(item):
    """{'T': tier, 'IR': item rarity, ...} from the map's own header lines."""
    m = re.search(r'\(Tier (\d+)\)', ' '.join(item['names'])) or re.search(r'^Waystone Tier: (\d+)', item['text'], re.M)
    f = {'T': int(m[1]) if m else 0}
    for k, line, _ in MAP_LINE:
        m = re.search(r'^[\w ]*%s: \+?(\d+)%%' % line, item['text'], re.M)
        if m: f[k] = int(m[1])
    return f


def map_price(item):
    """-> (divine or None, stats, the search that set the price). Uses only searches this map fully meets,
    plus part of the way to the next step of the same stat."""
    load_prices(); f, best = map_stats(item), None
    for need, price in MAPS:
        if not all(f.get(k, 0) >= v for k, v in need.items()): continue
        one = [k for k in need if k != 'T']
        if len(one) == 1:
            k = one[0]
            up = min(((n[k], p) for n, p in MAPS if n.get('T') == need['T'] and set(n) == set(need) and n[k] > need[k] and p > price), default=None)
            if up and f[k] < up[0]: price *= (up[1] / price) ** (.6 * (f[k] - need[k]) / (up[0] - need[k]))
        if best is None or price > best[0]: best = price, need
    return (best[0] if best else None), f, (best[1] if best else {})


def tablet_grade(item):
    """Average roll of a tablet's mods, or None."""
    base = base_of(item)
    if not base: return None
    got = [g for l, k in item['mods'] if k not in ('implicit', 'enchant', 'rune') for g in [grade(l, set(data()[1][base]))] if g is not None]
    return statistics.mean(got) if got else None
