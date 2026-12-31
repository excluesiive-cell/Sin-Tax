"""Pricing brain: reads copied PoE2 item text, compares it with live poe.ninja prices."""
import datetime, json, math, re, statistics, time, urllib.parse, urllib.request

API = "https://poe.ninja/poe2/api/economy/"
EXCHANGE = ['Currency', 'Fragments', 'Abyss', 'UncutGems', 'LineageSupportGems', 'Essences', 'SoulCores',
            'Idols', 'Runes', 'Ritual', 'Expedition', 'Delirium', 'Breach', 'Verisium', 'Forgemarks']
STASH = ['UniqueWeapons', 'UniqueArmours', 'UniqueAccessories', 'UniqueFlasks', 'UniqueCharms', 'UniqueJewels',
         'UniqueTablets', 'UniqueSanctumRelics', 'PrecursorTablets']
SELL, BARGAIN, STACK, BREAK, LOOK, INFO, LISTED = 'sell', 'bargain', 'stack', 'no', 'look', 'info', 'listed'
NUM = r'[+-]?\d+(?:\.\d+)?'

CATEGORY = {
    'Body Armours': 'armour.chest', 'Helmets': 'armour.helmet', 'Gloves': 'armour.gloves', 'Boots': 'armour.boots',
    'Shields': 'armour.shield', 'Tower Shields': 'armour.shield', 'Targes': 'armour.shield', 'Crest Shields': 'armour.shield', 'Kite Shields': 'armour.shield', 'Round Shields': 'armour.shield', 'Bucklers': 'armour.buckler', 'Foci': 'armour.focus', 'Quivers': 'armour.quiver',
    'Rings': 'accessory.ring', 'Amulets': 'accessory.amulet', 'Belts': 'accessory.belt', 'Jewels': 'jewel',
    'Wands': 'weapon.wand', 'Sceptres': 'weapon.sceptre', 'Staves': 'weapon.staff', 'Quarterstaves': 'weapon.warstaff',
    'Bows': 'weapon.bow', 'Crossbows': 'weapon.crossbow', 'Spears': 'weapon.spear',
    'One Hand Maces': 'weapon.onemace', 'Two Hand Maces': 'weapon.twomace', 'Talismans': 'weapon.talisman',
    'One Hand Swords': 'weapon.onesword', 'Two Hand Swords': 'weapon.twosword', 'Daggers': 'weapon.dagger', 'Claws': 'weapon.claw',
    'One Hand Axes': 'weapon.oneaxe', 'Two Hand Axes': 'weapon.twoaxe', 'Flails': 'weapon.flail',
}


# ------------------------------------------------------------------ prices
def _get(path, kind, league):
    url = API + path + '?' + urllib.parse.urlencode({'league': league, 'type': kind})
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (personal price checker)',
                                               'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


class Market:
    def __init__(self):
        self.when = 0
        self.rates = {}
        self.stack = {}     # name -> (divine each, traded volume in divine, 7 day change %, poe.ninja group)
        self.ids = {}       # trade site's short id -> name
        self.stash = []     # unique / tablet lines
        self.missing = []

    def load(self, league):
        """Fetch everything first, then swap in, so a failed refresh keeps the old prices."""
        stack, stash, rates, missing, ids = {}, [], {}, [], {}
        for kind in EXCHANGE:
            try:
                j = _get('exchange/current/overview', kind, league)
            except Exception:
                missing.append(kind); continue
            rates = rates or j['core']['rates']
            names = {i['id']: i['name'] for i in j['items'] + j['core']['items']}
            ids.update(names)
            for l in j['lines']:
                if l['id'] in names and l.get('primaryValue'):
                    stack[names[l['id']]] = (l['primaryValue'], l.get('volumePrimaryValue') or 0,
                                                 (l.get('sparkline') or {}).get('totalChange') or 0, kind)
            time.sleep(.15)
        for kind in STASH:
            try:
                j = _get('stash/current/item/overview', kind, league)
            except Exception:
                missing.append(kind); continue
            for l in j['lines']:
                if l.get('primaryValue'):
                    stash.append({k: l.get(k) for k in ('name', 'baseType', 'variant', 'primaryValue', 'listingCount',
                                                        'corrupted', 'explicitModifiers', 'grantedSkillModifiers')} | {'kind': kind, 'trend': (l.get('sparkLine') or {}).get('totalChange') or 0})
            time.sleep(.15)
        if not stack or not rates.get('chaos') or not rates.get('exalted'):
            raise RuntimeError('no prices came back for league "%s"' % league)
        stack.setdefault('Divine Orb', (1.0, 1e9, 0, 'Currency'))
        self.stack, self.stash, self.rates, self.missing, self.ids, self.when = stack, stash, rates, missing, ids, time.time()

    def price(self, div, down=False):
        """A price you can actually type in: whole number, one currency, closest fit (or just under)."""
        for name, rate in (('Divine', 1), ('Chaos', self.rates['chaos']), ('Exalted', self.rates['exalted'])):
            v = div * rate
            n = round(v)
            if down and n > v * 1.02: n = max(1, int(v))     # never round an undercut back up
            if (v >= 1 and abs(n - v) / v <= .04) or (n >= 1 and name == 'Exalted'):
                return '%s %s' % (format(n, ','), name)
        return 'under 1 Exalted'


# ------------------------------------------------------------------ reading items
def parse(text):
    text = text.replace('\r', '').strip()
    note = re.search(r'^Note: ~(?:b/o|price) ([\d.,]+) (\w+)', text, re.M)
    text = re.sub(r'\n-{4,}\nNote: .*', '', text).strip()        # your own price tag is not part of the item
    if not re.match(r'(Item Class|Rarity): ', text):
        return None
    secs = [[l.strip() for l in s.strip().split('\n') if l.strip()] for s in re.split(r'\n-{4,}\n?', text)]
    secs = [x for x in secs if x]
    head = secs[0]
    it = {'class': '', 'rarity': '', 'names': [], 'mods': [], 'stack': 1, 'ilvl': 0, 'level': 0, 'quality': 0,
          'sockets': 0, 'text': text, 'note': None}
    cur = note and {'div': 'Divine', 'exa': 'Exalted', 'cha': 'Chaos'}.get(note[2][:3].lower())
    if cur: it['note'] = '%s %s' % (note[1], cur)
    for l in head:
        if l.startswith('Item Class: '): it['class'] = l[12:]
        elif l.startswith('Rarity: '): it['rarity'] = l[8:]
        elif not l.startswith('You cannot use'): it['names'].append(l)
    if not it['names']:
        return None
    it['names'] = [re.sub(r'^(Superior|Exceptional) ', '', n) for n in it['names']]
    it['unid'] = bool(re.search(r'^Unidentified( \(Tier \d+\))?$', text, re.M))
    it['corrupted'] = bool(re.search(r'^(Twice )?Corrupted$', text, re.M))
    m = re.search(r'^Stack Size: ([\d.,\s]+)/', text, re.M)
    if m: it['stack'] = int(re.sub(r'\D', '', m[1]) or 1)
    for key, pat in (('ilvl', r'^Item Level: (\d+)'), ('level', r'^Level: (\d+)'), ('quality', r'^Quality[^:\n]*: \+(\d+)')):
        m = re.search(pat, text, re.M)
        if m: it[key] = int(m[1])
    m = re.search(r'^Sockets: (.+)$', text, re.M)
    if m: it['sockets'] = len(m[1].split())
    started = False
    for s in secs[1:]:
        if s[0].startswith('Item Level'):
            started = True; continue
        if not started: continue
        under = ''
        for l in s:
            if l.startswith('{'): under = header_kind(l); continue
            if l.startswith('('): continue
            tag = re.search(r'\((implicit|rune|enchant|crafted|fractured|desecrated|augmented)\)$', l)
            kind = tag[1] if tag and tag[1] != 'augmented' else under or 'explicit'
            l = re.sub(r'\s*\([a-z]+\)$', '', l)
            l = re.sub(r'(?<=\d)\(' + NUM + r'(?:-' + NUM + r')?\)', '', l)      # Ctrl+Alt+C shows ranges
            l = re.sub(r' — Unscalable Value$', '', l)
            it['mods'].append((l, kind))
    return it


def header_kind(l):
    """The game's own line above a mod, like { Fractured Prefix Modifier "Fecund" (Tier: 1) } -> what kind it is, '' if ordinary."""
    l = l.split('"')[0]
    return next((k for w, k in (('Fractured', 'fractured'), ('Desecrated', 'desecrated'), ('Crafted', 'crafted'), ('Implicit', 'implicit'), ('Enhancement', 'enchant')) if w in l), '')


def template(line):
    return re.sub(NUM, '#', line)


def numbers(line):
    return [float(x) for x in re.findall(NUM, line)]


def clean(t):
    return re.sub(r'\[(?:[^\]|]*\|)?([^\]]*)\]', r'\1', t)


def rolls(item, line):
    """(mods matched, average roll 0..1 or None) of a unique against its possible ranges."""
    have = {}
    for l, k in item['mods']: have.setdefault(template(l), numbers(l))
    hit, scores = 0, []
    for m in line.get('explicitModifiers') or []:
        for t in clean(m['text']).split('\n'):
            rng = []
            def sub(x):
                a, b = (float(x[1]), float(x[2])) if x[1] is not None else (float(x[0]),) * 2
                rng.append((a, b)); return '#'
            t = re.sub(r'\+?\((' + NUM + r')-(' + NUM + r')\)|' + NUM, sub, t.strip())
            v = have.get(t)
            if v is None or len(v) != len(rng): continue
            hit += 1
            for x, (a, b) in zip(v, rng):
                if a != b: scores.append(max(0, min(1, (x - a) / (b - a))))
    return hit, (sum(scores) / len(scores) if scores else None)


def skill_level(item, line):
    """(your level, usual lowest, usual highest, name) of the skill a unique grants, when that varies."""
    for s in line.get('grantedSkillModifiers') or []:
        m = re.match(r'Level \((\d+)-(\d+)\) (.+)', clean(s['text']))
        if not m: continue
        for l, _ in item['mods']:
            g = re.match(r'Grants Skill: Level (\d+) (.+)', l)
            if g and g[2].strip().lower() == m[3].strip().lower(): return int(g[1]), int(m[1]), int(m[2]), m[3]


def base_cut(value, trend, listed=None, vol=None, roll=None):
    """How far under the going price to ask, before anything learned from real sales."""
    if vol is not None: cut = .10 if vol < 1 else .03
    else: cut = .03 if listed >= 500 else .05 if listed >= 100 else .10 if listed >= 10 else .15
    if value >= 50 and (listed is None or listed >= 10): cut = min(cut, .05)     # 10% of a fortune is a fortune
    if trend <= -10: cut += .05
    if roll is not None and roll <= .2: cut += .10
    if roll is not None and roll >= .8: cut = -.25 if roll >= .97 else -.10 if roll >= .9 else 0       # the going price is for ordinary rolls
    return cut


def learn(sales, listed, now):
    """Compare real sales with the rules. -> (change to the cut, timed sales so far)
    Items still sitting unsold count as slow, otherwise only the quick sellers would be heard."""
    done = [x for x in sales if x.get('listed') and x.get('value') and x.get('base') is not None][-30:]
    if len(done) < LEARN: return 0.0, len(done)
    hours = [(x['sold'] - x['listed']) / 3600 for x in done]
    hours += [h for h in ((now - t['listed']) / 3600 for t in listed if t.get('base') is not None) if h > 48]
    typical = statistics.median(hours)
    used = statistics.median((1 - x['ask'] / x['value']) - x['base'] for x in done)
    return max(-.05, min(.15, used + (-.01 if typical < 2 else .02 if typical > 48 else 0))), len(done)


LEARN = 20      # timed sales needed before the cuts change


def judge(item, market, min_chaos, nudge=0.0, past=None, sales=()):
    import brain        # here, because brain needs this module first
    """-> dict: verdict, title, why[], ask (divine), value, base cut, floor"""
    slot = max(min_chaos / market.rates['chaos'], least(market)); exalt = 1 / market.rates['exalted']
    P, Q = market.price, lambda v: market.price(v, True)
    names = item['names']
    def out(v, title, why, ask=None, **k): return {'verdict': v, 'title': title, 'why': why, 'ask': ask, 'value': None, 'base': None, 'floor': None, **k}
    def sell(value, trend, why, runes=0, **k):
        base = base_cut(value, trend, **k); cut = max(0.0, base + nudge) if base > 0 else base; ask = value * (1 - cut)
        floor = value * (.70 if base >= .15 else .80); step = .95 if base <= .05 else .90
        first = ('With its runes it is worth about %s. ' if runes else 'Going price is %s. ') % P(value) + ('Yours has %s rolls, so ask %d%% more.' % ('nearly perfect' if base <= -.2 else 'great', round(-cut * 100)) if cut < 0 else 'Yours has good rolls, so ask for all of it.' if not cut else 'This is about %d%% under, to sell faster.' % round(cut * 100))
        lines = [first]
        if trend <= -10: lines.append('It dropped %d%% this week, so sell it soon.' % round(-trend))
        lines += ['Not sold after a day? Drop it to %s.' % Q(max(ask * step, floor)), 'Do not go below %s.' % P(floor)]
        return out(SELL, 'SELL FOR ' + Q(ask), lines + why, ask, value=value, base=base, floor=floor)
    def bargain(value, why, then='break it down'):
        ask = max(value, exalt)
        return out(BARGAIN, 'BARGAIN ' + Q(ask), why + ['Put it in a cheap shop tab. If nobody buys it in 2 days, %s.' % then], ask)
    def junk(why): return out(BREAK, 'BREAK DOWN', why + ['Disenchant it or sell it to a vendor.'])

    def again(past, usual=None):
        why = ['You sold one for %s.' % P(past[0])]
        if usual: why += ['The usual price is only %s, so what yours has on it matters a lot.' % P(usual),
                          'If it is as good as the one you sold, start here and halve it each day. If not, look it up first.']
        return out(LOOK, 'TRY ' + P(past[0]), why, past[0], floor=usual and usual * .8, past=True)

    # --- currency, runes, gems, anything sold by the stack
    cand = [names[-1], names[0]]
    if item['level']: cand.insert(0, '%s (Level %d)' % (names[-1], item['level']))
    hit = next((n for n in cand if n in market.stack), None)
    if hit and item['rarity'] != 'Unique':
        each, vol, trend, _ = market.stack[hit]
        n = item['stack']; total = each * n
        if hit in ('Divine Orb', 'Exalted Orb', 'Chaos Orb'):
            return out(INFO, 'KEEP IT: THIS IS MONEY', ['Your %d are worth about %s.' % (n, P(total))])
        why = ['Worth about %s each.' % P(each)] if n > 1 else []
        if total < slot:
            need = math.ceil(slot / each)
            return out(STACK, 'STACK UP TO ' + format(need, ','),
                       ['You have %s, worth about %s.' % (format(n, ','), P(total)),
                        'Sell once you have about %s, or just use them.' % format(need, ',')]
                       + (['It dropped %d%% this week, so do not hold it for long.' % round(-trend)] if trend <= -10 else []))
        if vol < 1: why.append('Hardly anyone trades this one, so it may sell slowly.')
        return sell(total, trend, why + ['Use the Currency Exchange if it takes this item.'], vol=vol)

    # --- uniques
    if item['rarity'] == 'Unique':
        if item['unid'] or len(names) < 2:
            base = names[-1]; best = {}
            for l in market.stash:
                if l['baseType'] == base and l['kind'] != 'PrecursorTablets':
                    best[l['name']] = min(l['primaryValue'], best.get(l['name'], 1e9))
            if not best: return out(LOOK, 'IDENTIFY IT FIRST', ['No price found for a unique on this base.'])
            top = sorted(best.items(), key=lambda x: -x[1])
            why = ['%s: %s' % (n, P(v)) for n, v in top[:4]]
            if top[0][1] < slot and (top[-1][1] >= least(market) or top[0][1] < least(market)): return bargain(top[-1][1], ['Even the best it could be is cheap.'] + why)
            return out(LOOK, 'IDENTIFY IT FIRST', ['It could be:'] + why)
        lines = [l for l in market.stash if l['name'] == names[0]]
        lines = [l for l in lines if l['baseType'] == names[1]] or lines
        lines = [l for l in lines if bool(l['corrupted']) == item['corrupted']] or lines
        if not lines and past: return again(past)
        if not lines: return out(LOOK, 'NO MARKET PRICE', ['Nobody is selling this unique right now, so it may be very rare. Do not sell it cheap.'])
        scored = [(rolls(item, l), l) for l in lines]
        most = max(x[0][0] for x in scored)
        scored = sorted((x for x in scored if x[0][0] == most), key=lambda x: x[1]['primaryValue'])
        (_, roll), l = scored[0]; top = scored[-1][1]['primaryValue']
        if past and past[0] >= 2 * top and past[0] >= slot: return again(past, top)
        v, cnt, why = l['primaryValue'], l['listingCount'] or 0, []
        if bool(l['corrupted']) != item['corrupted']:
            why.append('That price is for one that is %scorrupted; yours may differ.' % ('' if l['corrupted'] else 'not '))
        if top > v * 1.3 and top >= slot:
            return out(LOOK, 'TRY ' + Q(top * .95), why + [
                'Versions of this sell from %s to %s, and I cannot tell which one yours is.' % (P(v), P(top)),
                'Start here so you do not give away a good one, then lower it each day until it sells.',
                'Do not go below %s.' % P(v * .8)], top * .95, floor=v * .8)
        usual = v; raised = False; lvl = skill_level(item, l); cost, gems = brain.rune_value(item, market); extra = 0
        if lvl and lvl[0] >= lvl[2]:
            times = {'The Searing Touch': 5.5, 'Benevolence': 23}.get(item['names'][0]); few = lvl[2] - lvl[1] >= 3; v *= times or (1.1 if not few else 5 if usual < 1 else 2 if usual < 10 else 1.3); raised = True
            why.append('It has level %d %s; most have %d-%d. %s' % (lvl[0], lvl[3], lvl[1], lvl[2], 'Real listings with that level cost far more.' if times else 'That is rare, so I start higher. Check the market first.' if few else 'So I start a little higher.'))
        if cost > max(usual * .1, exalt * 3):       # the buyer gets the runes too, but would not pay full price for them
            extra = cost * .6; v += extra; why.append('Includes about %s for its runes (%s).' % (P(extra), ', '.join(dict.fromkeys(gems))))
        if past: why.append('You sold one for %s.' % P(past[0]))
        if lvl and lvl[0] >= lvl[2] and v >= slot:
            if roll is not None: why.append('Your rolls are about %d%% of the way to perfect.' % round(roll * 100))
            return out(LOOK, 'TRY ' + P(v), ['The usual price is %s.' % P(usual)] + why + ['Not sold after a day? Drop it to %s.' % Q(max(v * .7, usual * .8))], v, floor=usual * .8, step=.7, raised=raised, plain=usual)
        if roll is not None: why.append('Your rolls are about %d%% of the way to perfect.' % round(roll * 100))
        odd = [w for w, yes in (('has extra sockets', item['sockets'] >= 3),
                                ('has an enchant', any(k == 'enchant' for _, k in item['mods'])), ('has high quality', item['quality'] > 20)) if yes]
        if odd and v < slot:
            start = max(v * 3, slot)
            return out(LOOK, 'TRY ' + P(start), ['The usual price is only %s, but yours %s, which can be worth more.' % (P(v), ' and '.join(odd)),
                       'Start here so you do not give it away, then halve it each day until it sells.', 'Do not go below %s.' % P(max(v * .8, exalt))] + why, start, floor=max(v * .8, exalt), step=.5)
        if odd: why.append('Yours %s, which can be worth more. Try a higher price first.' % ' and '.join(odd))
        if v < slot:
            if v < exalt: return junk(['It sells for less than 1 Exalted.'] + why)
            return bargain(v, ['Going price is %s, too cheap for a good shop slot.' % P(v)] + why)
        if cnt < 10: why.append('Only %d are listed, so the price is shaky.' % cnt)
        return sell(v, l['trend'], why, extra, listed=cnt, roll=roll)

    # --- tablets
    full = ' '.join(names)
    tab = [l for l in market.stash if l['kind'] == 'PrecursorTablets' and l['baseType'] in full]
    if tab:
        same = [l for l in tab if l['variant'] == item['rarity']]
        if not same: return out(LOOK, 'NO MARKET PRICE', ['No price for this kind of tablet right now.'])
        l = same[0]; v, cnt = l['primaryValue'], l['listingCount'] or 0
        g = brain.tablet_grade(item)
        why = ['Usual price for a %s one.' % item['rarity'].lower()]
        if g is not None:
            v *= .85 + .5 * g; why = ['Usual price is %s. Your mods are %s rolls, so I %s it.' % (P(l['primaryValue']), brain.words(g), 'raised' if g > .3 else 'lowered')]
        if cnt < 10: why.append('Only %d are listed, so the price is shaky.' % cnt)
        if v < slot: return bargain(v, ['Going price is %s.' % P(v)] + why)
        return sell(v, l['trend'], why, listed=cnt)

    # --- maps and charms
    if item['class'] == 'Waystones':
        if item['unid']: return out(LOOK, 'IDENTIFY IT FIRST', ['Most are cheap, but some mods make a map worth several Divine.'])
        value, f, need = brain.map_price(item)
        if item['rarity'] != 'Normal' and len(f) == 1: return out(LOOK, 'NO MARKET PRICE', ['I could not read this map\'s numbers, like Item Rarity and Pack Size, so I will not guess.'])
        if value is None: return out(LOOK, 'NO MARKET PRICE', ['I have no listings for this kind of map yet.'])
        good = [(k, name) for k, _, name in brain.MAP_LINE if k in need]
        tail = ['From real map listings on %s%s.' % (brain.checked_on(), ', which is getting old' if brain.days_old() > 10 else '')]
        if good: tail.insert(0, 'What sells it: ' + ' and '.join('%d%% %s' % (f[k], name) for k, name in good) + '.')
        if value < exalt * 6: return bargain(value, ['Thousands like it are for sale for a few Exalted, so just run it or sell it cheap.'] + tail, 'run it')
        if value < slot * 1.5: tail.insert(0, 'Thousands are listed around this price, so it may sell slowly. Running it is fine too.')
        if value < slot: return bargain(value, ['Going price is %s.' % P(value)] + tail, 'run it')
        return sell(value, 0, tail, listed=50)
    if item['class'] == 'Charms' and item['rarity'] != 'Unique':
        brain.load_prices()
        if brain.CHARMS: return bargain(brain.CHARMS[0][1], ['Magic charms like this are listed for about %s, whatever is on them.' % P(brain.CHARMS[0][1])])

    # --- gear with random mods: nothing prices these, so every number here is a starting guess
    if item['class'] in CATEGORY:
        if item['unid']: return out(LOOK, 'IDENTIFY IT FIRST', ['Nobody can price it until the mods show.'])
        if item['rarity'] == 'Normal':
            if item['ilvl'] >= 82 or item['sockets'] >= 3 or item['quality'] > 20:
                return out(LOOK, 'NO MARKET PRICE', ['Good crafting base (item level %d). Some of these sell to crafters.' % item['ilvl']])
            return junk(['Plain white item with nothing special about it.'])
        value, lines, notes, used = brain.price_gear(item, market.rates, sales)
        cost, gems = brain.rune_value(item, market)
        if cost > max(value * .1, exalt * 3): value += cost * .6; notes.append('Includes about %s for its runes (%s).' % (P(cost * .6), ', '.join(dict.fromkeys(gems))))
        tail = [('From its stats and %d of your own sales.' % used) if used >= brain.LEARN else 'Based on real listings of similar items from %s%s.' % (brain.checked_on(), ', which is getting old' if brain.days_old() > 10 else '') if brain.checked(item) else 'I have no real listings for this kind of item yet, so this is a guess.']
        best = brain.top_stats(item) if value < slot * 3 and used < brain.LEARN and item['class'] != 'Jewels' else 0
        if best >= 4:       # looks strong, prices cheap: more likely a gap in what I know than a bargain
            start = max(value * 3, .5)
            return out(LOOK, 'TRY ' + P(start), ['It has %d top-tier stats, but the closest listings I know of are only about %s.' % (best, P(value)),
                       'I may be missing something, so start high and halve it each day until it sells.', 'Do not go below %s.' % P(max(value, exalt))] + lines + notes, start, floor=max(value, exalt), step=.5)
        if value < exalt * 1.5: return junk((lines[:3] or ['No stats buyers usually pay for.']) + notes[:1])
        if value < slot: return bargain(value, lines + notes + tail)
        return out(LOOK, 'TRY ' + P(value), lines + notes + tail + ['Not sold after a day? Drop it to %s.' % Q(value * .7)], value)

    return out(LOOK, 'NO MARKET PRICE', ['There is no live price for this kind of item.'])


def least(market):
    """The lowest price ever worth suggesting. The shop takes whole numbers, so more than 1 Exalted means 2."""
    return 2 / market.rates['exalted']


def worth(res, item, market):
    """Never suggest selling for 1 Exalted or less, whichever rule came up with the price."""
    if res['verdict'] not in (SELL, BARGAIN, LOOK) or not res['ask'] or market.price(res['ask'], True) not in ('1 Exalted', 'under 1 Exalted'): return res
    kept = [w for w in res['why'] if not re.search(r'cheap (shop )?tab|Do not go below|does not sell:|Not sold after|start here|You picked', w, re.I)][:3]
    end = 'Run it yourself instead.' if item['class'] in ('Waystones', 'Trial Coins', 'Inscribed Ultimatum') or 'Tablet' in item['names'][-1] else 'Disenchant it or sell it to a vendor.'
    return {**res, 'verdict': BREAK, 'title': 'BREAK DOWN', 'ask': None, 'value': None, 'base': None, 'floor': None, 'fast': None, 'max': None,
            'why': ['It would sell for about 1 Exalted or less, so it is not worth a shop slot.'] + kept + [end]}


def advise(item, market, min_chaos, nudge, sales):
    """judge(), but it also remembers what you sold the same thing for."""
    names = [n.lower() for n in item['names']]; same = {names[0], ' '.join(names)}
    old = [x for x in sales if x['title'].lower() in same and not x.get('lucky') and time.time() - x['sold'] < 14 * 86400] if item['rarity'] != 'Rare' and not item['unid'] else []
    past = max(((x['ask'], x['sold']) for x in old), default=None)
    res = judge(item, market, min_chaos, nudge, past, sales)
    if past and res['title'] == 'NO MARKET PRICE':
        latest = max(old, key=lambda x: x['sold'])['ask']; low = min(x['ask'] for x in old)
        why = ['No market price, but you sold %s, latest for %s.' % ('%d of these' % len(old) if len(old) > 1 else 'one', market.price(latest))]
        res = {**res, 'title': 'TRY ' + market.price(latest), 'why': why, 'ask': latest, 'floor': low * .8}
    if item.get('look'):
        import lookup
        res = lookup.decide(res, item, market, min_chaos)
    if res['verdict'] == BREAK and item['class'] == 'Jewels' and item['rarity'] == 'Rare' and not res.get('live'):
        # my table misses most stat mixes, so without live listings never call a jewel junk
        low = least(market); ask = max(min_chaos / market.rates['chaos'], low)
        res = {**res, 'verdict': LOOK, 'title': 'TRY ' + market.price(ask, True), 'ask': ask, 'floor': low, 'step': .5,
               'why': ['I have no live listings for this one yet, and some jewels are worth more than they look.', 'Start here, then halve it each day until it sells.']}
    import plan
    res = worth(plan.improve(res, item, market, sales), item, market)
    if item.get('note'):
        n, cur = item['note'].split(' '); mine = float(n.replace(',', '')) / {'Divine': 1, 'Chaos': market.rates['chaos'], 'Exalted': market.rates['exalted']}[cur]
        far = mine / res['ask'] if res['ask'] else 1
        res = {**res, 'why': ['You have it priced at %s%s.' % (item['note'], ', about %d times what I would ask' % round(far) if far >= 1.75 else ', well under what I would ask' if far < .7 else '')] + res['why']}
    return res


SOLD = re.compile(r"Sold:\s*(.+?)\s+For:\s*([\d,.]+)\s*x?\s*([A-Za-z][A-Za-z' ]*?)\s*(just now|yesterday|(?:\d+|an?|a few)\s+(?:second|minute|hour|day|week|month)s?\s+ago)", re.I)


def read_history(text, market, now):
    """The trade site's merchant history, as copied text -> sale records. Its times are rough, so these are marked."""
    size = {'second': 1, 'minute': 60, 'hour': 3600, 'day': 86400, 'week': 604800, 'month': 2592000}
    each = {n.lower(): (n, v[0]) for n, v in market.stack.items()}
    out, missed = [], 0
    for k, m in enumerate(SOLD.finditer(text)):
        cur = each.get(' '.join(m[3].split()).lower()); when = m[4].lower()
        try: n = float(m[2].replace(',', ''))
        except ValueError: n = 0
        if not cur or not n > 0: missed += 1; continue
        if when == 'just now': back, slack = 0, 600
        elif when == 'yesterday': back, slack = 30 * 3600, 20 * 3600
        else:
            u = next(s for s in size if s in when); d = re.match(r'\d+', when); q = int(d[0]) if d else 1
            back, slack = (q + (.25 if u == 'day' else 0)) * size[u], max(900, size[u] * 1.1)
        short = cur[0][:-4] if cur[0].endswith(' Orb') else cur[0]
        out.append({'title': ' '.join(m[1].split()), 'ask': n * cur[1], 'text': '%s %s' % (format(n, ',.10g'), short), 'sold': now - back - k * .001,
                    'listed': None, 'value': None, 'base': None, 'item': None, 'track': None, 'rough': slack, 'lucky': text[m.end():m.end() + 9].strip().lower().startswith('[lucky]')})
    return out, missed


def same_name(t):
    """'3x Foo', '3 × Foo' and 'Superior Foo' are all 'foo'."""
    return re.sub(r'^(superior|exceptional) ', '', re.sub(r'^[\d,]+\s*[x×]\s+', '', ' '.join(t.lower().split())))


def read_api(rows, market):
    """The trade site's own sale records, passed on by the Chrome add-on -> sale records with exact times."""
    out, missed = [], 0
    for r in rows if isinstance(rows, list) else []:
        try:
            i, n, cur = r['item'], float(r['price']['amount']), str(r['price']['currency'])
            when = datetime.datetime.fromisoformat(str(r['time']).replace('Z', '+00:00')).timestamp()
            name, base = clean(str(i.get('name') or '')), clean(str(i.get('typeLine') or ''))
            full = ' '.join((name + ' ' + base).split()); k = int(i.get('stackSize') or 1)
            each = market.stack.get(market.ids.get(cur) or {'divine': 'Divine Orb', 'chaos': 'Chaos Orb', 'exalted': 'Exalted Orb'}.get(cur))
            if not full or not 0 < n < 1e9 or not each or not r.get('item_id'): raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError): missed += 1; continue
        short = market.ids.get(cur) or cur.title() + ' Orb'
        out.append({'title': '%s × %s' % (format(k, ','), full) if k > 1 else full, 'ask': n * each[0],
                    'text': '%s %s' % (format(n, ',.10g'), short[:-4] if short.endswith(' Orb') else short), 'sold': when, 'listed': None,
                    'value': None, 'base': None, 'item': None, 'track': None, 'lucky': False, 'id': '%s|%s' % (r['item_id'], r['time'])})
    return out, missed


def sync(sales, items, new, hidden=()):
    """Add exact sales. One already here from a copied page or the Sold button gets its real time instead of a twin.
    One that matches something in My items takes it along. -> (sales, items, the added ones)"""
    known = {x.get('id') for x in sales} | set(hidden)
    old, sales, items, added = sorted((x for x in sales if not x.get('id')), key=lambda x: x['sold']), list(sales), list(items), []
    alike = lambda a, b: a == b or a.startswith(b + ' ') or b.startswith(a + ' ')
    for x in sorted(new, key=lambda x: x['sold']):
        if x['id'] in known: continue
        known.add(x['id']); a = same_name(x['title'])
        def twin(o):
            late = o['sold'] - x['sold']        # the Sold button is pressed some time after the sale itself
            return o.get('text') == x['text'] and alike(a, same_name(o['title'])) and (abs(late) <= o['rough'] + 600 if o.get('rough') else -600 <= late <= 3 * 86400)
        o = next((o for o in old if twin(o)), None)
        if o:
            old = [y for y in old if y is not o]
            o.update(id=x['id'], sold=max(x['sold'], o.get('listed') or 0)); o.pop('rough', None); continue
        def mine(i):
            t = i.get('track')
            if a != same_name(' '.join(i['names'])): return False
            if t: return x['sold'] >= t['listed'] - 600 and (i['rarity'] == 'Rare' or t['text'] == x['text'])
            return i['rarity'] == 'Rare' and len(i['names']) > 1 and not i['unid']
        i = next((i for i in items if mine(i)), None)
        if i:
            t = i.get('track'); items = [y for y in items if y is not i]
            x.update(item=i['text'], track=t, craft=i.get('craft'))
            if t: x.update(listed=t['listed'], value=t['value'], base=t['base'], sold=max(x['sold'], t['listed']))
        sales.append(x); added.append(x)
    return sorted(sales, key=lambda x: x['sold']), items, added


def merge(sales, new):
    """Add only sales not already there: same item, same price, about the same time. Each old one matches once,
    walking both lists in time order so a run of identical sales pairs up properly."""
    left, added = sorted(sales, key=lambda x: x['sold']), []
    for x in sorted(new, key=lambda x: x['sold']):
        a = same_name(x['title'])
        twin = next((o for o in left if o.get('text') == x['text'] and (a == same_name(o['title']) or a.startswith(same_name(o['title']) + ' '))
                     and abs(o['sold'] - x['sold']) <= x['rough'] + (o.get('rough') or 0)), None)
        if twin: left = [o for o in left if o is not twin]
        else: added.append(x)
    return sorted(sales + added, key=lambda x: x['sold']), len(added)


def ago(hours):
    return '%d min' % max(1, hours * 60) if hours < 1 else '%d h' % hours if hours < 48 else '%d days' % (hours / 24)


def follow(track, res, market, now):
    """Advice for something already in the shop. res is today's fresh verdict for the same item."""
    P, Q = market.price, lambda v: market.price(v, True)
    ask, waited, since = track['ask'], (now - track['listed']) / 3600, (now - track['changed']) / 3600
    why = ['Listed %s ago for %s.' % (ago(waited), track['text'])]
    def out(title, extra, new=None): return {'verdict': LISTED, 'title': title, 'why': why + extra, 'ask': ask, 'new': new, 'value': None, 'base': None, 'floor': None}
    if res['value']: why.append('Going price now is %s.' % P(res['value']))
    fair = res.get('usual') or res['ask']         # the ordinary price: a hopeful start must not send it back up
    if res.get('live') and fair and fair > ask * 1.5 and fair - ask > 3 / market.rates['exalted']:
        return out('RAISE TO ' + Q(fair), ['Others ask a lot more for the same thing, so yours is too cheap.'] + res['why'][:1], fair)
    if track['kind'] == BARGAIN:
        return out('TIME TO BREAK DOWN', ['Two days with no buyer. Disenchant it or sell it to a vendor.']) if waited >= 48 else out('LISTED FOR ' + track['text'], [])
    if since < res.get('hours', 24): return out('LISTED FOR ' + track['text'], ['Give it %s before you change the price.' % ('12 hours' if res.get('hours') == 12 else 'a day')])
    floor = res['floor'] or 0; step = .70 if track['kind'] == LOOK and not floor else .95 if (res['base'] or 1) <= .05 else .90
    step = res.get('step') or step
    if res.get('past') and floor and ask > floor * 3: step = .5       # far above the usual price: find the real one quickly
    new = ask * step
    if res['ask'] and res['verdict'] == SELL: new = min(new, res['ask'])       # the market moved under us
    new = max(new, floor, least(market))
    if ask <= least(market) * 1.01: return out('TIME TO BREAK DOWN', ['Nobody bought it, and less than this is not worth a shop slot. Disenchant it or sell it to a vendor.'])
    if new >= ask * .99: return out('HOLD AT ' + track['text'], ['That is as low as I would go. Wait, or use it yourself.'])
    return out('DROP TO ' + Q(new), ['No buyer in %s, so lower it.' % ('12 hours' if res.get('hours') == 12 else 'a day')] + (['Do not go below %s.' % P(floor)] if floor else []), new)


# ------------------------------------------------------------------ browsing the whole market
GROUPS = ('Everything', 'Uniques', 'Currency', 'Runes & more', 'Gems', 'Tablets')


def catalog(market):
    """Everything with a price, dearest first."""
    out = []
    for name, (each, vol, trend, kind) in market.stack.items():
        group = {'Currency': 'Currency', 'UncutGems': 'Gems', 'LineageSupportGems': 'Gems'}.get(kind, 'Runes & more')
        sub = {'UncutGems': 'Uncut gem', 'LineageSupportGems': 'Lineage support gem', 'SoulCores': 'Soul core'}.get(kind, kind)
        out.append(dict(name=name, sub=sub, group=group, price=each, trend=trend, vol=vol, note='Rarely traded' if vol < 1 else '',
                        query={'type': name}))
    for l in market.stash:
        tablet = l['kind'] == 'PrecursorTablets'
        sub = [l['variant'] if tablet else l['baseType'], '' if tablet else l['variant'], 'Corrupted' if l['corrupted'] else '']
        q = {'type': l['baseType']} if tablet else {'name': l['name'], 'type': l['baseType']}
        f = {}
        if tablet and l['variant'] in ('Normal', 'Magic', 'Rare'):
            f['type_filters'] = {'filters': {'rarity': {'option': l['variant'].lower()}}}
        if l['corrupted']: f['misc_filters'] = {'filters': {'corrupted': {'option': 'true'}}}
        if f: q['filters'] = f
        n = l['listingCount'] or 0
        out.append(dict(name=l['name'], sub=', '.join(x for x in sub if x), group='Tablets' if tablet else 'Uniques',
                        price=l['primaryValue'], trend=l['trend'], vol=None, note='Only %d listed' % n if n < 10 else '', query=q))
    return sorted(out, key=lambda x: -x['price'])


def search(items, text, group='Everything'):
    """Every typed word has to appear; names that start with the text come first."""
    t = text.lower().replace('\u2019', "'").strip(); words = t.split()
    hit = [x for x in items if (group == 'Everything' or x['group'] == group)
           and all(w in (x['name'] + ' ' + x['sub']).lower() for w in words)]
    return sorted(hit, key=lambda x: (not x['name'].lower().startswith(t), not all(w in x['name'].lower() for w in words))) if t else hit


def amount(text, items):
    """'500 exalted' -> (500.0, item) or (500.0, None) when nothing matches"""
    m = re.match(r'\s*(\d[\d,]*(?:\.\d+)?|\.\d+)?\s*(?:x\s+)?(.*?)\s*$', text, re.S)
    n = min(float((m[1] or '1').replace(',', '')), 1e12); q = m[2].lower()
    stack = [x for x in items if x['vol'] is not None]
    main = {x['name']: x for x in stack if x['name'] in ('Divine Orb', 'Exalted Orb', 'Chaos Orb')}
    if not q: return n, main.get('Divine Orb')
    q1 = q[:-1] if q.endswith('s') and len(q) > 3 else q
    for x in main.values():
        if x['name'].lower().startswith((q, q1)) or q in x['name'].lower().replace('orb', 'orbs'): return n, x
    hits = search(stack, q) or search(stack, q1)
    return n, max(hits, key=lambda x: (x['name'].lower() in (q, q1), x['name'].lower().startswith(q1), x['vol'])) if hits else None


def movers(items):
    """Well traded things that moved most this week -> (rising, falling)"""
    good = [x for x in items if x['vol'] is not None and x['vol'] >= 20 and x['name'] != 'Divine Orb']
    return (sorted((x for x in good if x['trend'] > 1), key=lambda x: -x['trend']),
            sorted((x for x in good if x['trend'] < -1), key=lambda x: x['trend']))


def item_link(item, league):
    q = {'name': item['names'][0], 'type': item['names'][1]} if item['rarity'] == 'Unique' and len(item['names']) > 1 else {'type': item['names'][-1]}
    if item['corrupted']: q['filters'] = {'misc_filters': {'filters': {'corrupted': {'option': 'true'}}}}
    return market_link({'query': q}, league)


def trade_page(league): return 'https://www.pathofexile.com/trade2/search/poe2/' + urllib.parse.quote(league)


def result_link(query, league): return 'https://www.pathofexile.com/trade2/search/poe2/%s/%s' % (urllib.parse.quote(league), urllib.parse.quote(query, safe=''))


def market_link(item, league):
    q = {'status': {'option': 'securable'}, 'stats': [{'type': 'and', 'filters': []}], **item['query']}
    return 'https://www.pathofexile.com/trade2/search/poe2/%s?q=%s' % (
        urllib.parse.quote(league), urllib.parse.quote(json.dumps({'query': q, 'sort': {'price': 'asc'}}, separators=(',', ':'))))
