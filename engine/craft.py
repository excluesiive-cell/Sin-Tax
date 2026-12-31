"""The crafting guide: what to do next to an item, what it costs, how often it works, and when to stop.
It tries every result in the game's own modifier list and prices each one with the same price model as everything else.
The real odds of each modifier are not public, so every kind of modifier counts the same here and better tiers count as rarer."""
import json, os, random, re
import brain, engine as E

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'craft.json')
TRUST, CAP = .7, 6          # how much of a price rise to believe; no single step is worth more than CAP times the item
RISKY = 5                   # Divine: from here on, never suggest a step that can remove a good modifier by chance
_mods = None


def mods():
    global _mods
    if _mods is None:
        try:
            with open(FILE, encoding='utf-8') as f: _mods = json.load(f)
        except (OSError, ValueError): _mods = []
    return _mods


def fits(tags, own):
    first = next((t for t in tags if t.lstrip('-') in own), '-')
    return first[0] != '-'


def same(a, b): return a.lower().replace('+', '') == b.lower().replace('+', '')


def owned(item, tags):
    """What is on the item: [{side, group, level, kind, lines}], or None when the copied text is not clear enough."""
    out = []
    for g in brain.details(item):
        if g['side'] in ('implicit', 'rune', 'enchant', 'skill', 'corruption'): continue
        if g['side'] not in ('prefix', 'suffix'): return None
        lines = [l['text'] for l in g['lines']]; hit = None
        for side, group, level, spawn, ls in mods():
            if side != g['side'][0] or len(ls) != len(lines) or not all(any(same(E.template(l), t.replace('+#', '#')) and len(E.numbers(l)) == len(lo) and all(a - .01 <= abs(v) <= b + .01 for v, a, b in zip(E.numbers(l), lo, hi)) for t, lo, hi in ls) for l in lines): continue
            if hit is None or fits(spawn, tags): hit = group, level
            if fits(spawn, tags): break
        out.append(dict(side=g['side'][0], group=hit and hit[0], level=hit and hit[1], kind=g['kind'], lines=lines))
    return out


def pool(tags, have, sides, ilvl, least=0):
    """Everything that could land: {(side, group): [(level, lines), ...]}"""
    taken, out = {h['group'] for h in have}, {}
    for side, group, level, spawn, lines in mods():
        if side in sides and level <= ilvl and group not in taken and fits(spawn, tags): out.setdefault((side, group), []).append((level, lines))
    for k, v in out.items(): v.sort(key=lambda x: x[0]); out[k] = [x for x in v if x[0] >= least] or v[-1:]
    return out


def written(lines):
    """A middle roll of a modifier, as item text."""
    out = []
    for t, lo, hi in lines:
        for a, b in zip(lo, hi):
            v = (a + b) / 2; t = re.sub(r'\+?#', lambda m: ('+' if m[0][0] == '+' else '') + format(round(v, 1) if b < 10 and b != int(b) else round(v), 'g'), t, count=1)
        out.append(t)
    return out


DEF = {'Armour': 'armour', 'Evasion Rating': 'evasion', 'Energy Shield': 'energy shield'}


def total(item, have, pat): return sum(sum(E.numbers(l)) / len(E.numbers(l)) for h in have for l in h['lines'] if re.match(pat, l, re.I) and E.numbers(l))


def with_mods(item, have, kept, new):
    """The same item with other modifiers on it, its armour or damage worked out again."""
    text = item['text']; after = kept + ([dict(lines=new)] if new else [])
    for name, word in DEF.items():
        m = re.search(r'^%s: ([\d,]+)' % name, text, re.M)
        if not m: continue
        inc, flat = r'\d+% increased (?!.*(damage|speed|recharge|threshold))[a-z ,]*' + word, r'\+?\d+ to (maximum )?' + word
        a, b = total(item, have, inc), total(item, after, inc); base = float(m[1].replace(',', '')) / (1 + a / 100)
        v = max(0, base + total(item, after, flat) - total(item, have, flat)) * (1 + b / 100); text = text[:m.start()] + '%s: %d' % (name, v) + text[m.end():]
    if brain.slot_of(item) == 'weapon':
        inc = r'\d+% increased physical damage$'; a, b = total(item, have, inc), total(item, after, inc)
        x, y = total(item, have, r'adds .* physical damage$'), total(item, after, r'adds .* physical damage$')
        def phys(m):
            f = lambda v: max(1, round((float(v) / (1 + a / 100) + y - x) * (1 + b / 100))); return 'Physical Damage: %d-%d' % (f(m[1]), f(m[2]))
        text = re.sub(r'^Physical Damage: (\d+)-(\d+)', phys, text, flags=re.M)
        s, t = total(item, have, r'\d+% increased attack speed$'), total(item, after, r'\d+% increased attack speed$')
        text = re.sub(r'^Attacks per Second: ([\d.]+)', lambda m: 'Attacks per Second: %.2f' % (float(m[1]) / (1 + s / 100) * (1 + t / 100)), text, flags=re.M)
        for e in ('Fire', 'Cold', 'Lightning'):
            pat = r'adds .* %s damage$' % e.lower(); d = total(item, after, pat) - total(item, have, pat)
            if d > 0 and not re.search(r'^(%s|Elemental) Damage: ' % e, text, re.M): text = re.sub(r'^(Attacks per Second)', '%s Damage: %d-%d\n\\1' % (e, d, d), text, count=1, flags=re.M)
    fixed = [m for m in item['mods'] if m[1] in ('implicit', 'rune', 'enchant')]
    return {**item, 'text': text, 'rarity': 'Rare', 'mods': fixed + [(l, 'explicit') for h in after for l in h['lines']]}


def worth(item, market): return brain.estimate(item, market.rates)[0]


def spread(item, have, kept, sides, ilvl, least, market, cache):
    """Every result of adding one random modifier: [(chance, price, what it adds)]"""
    tags = item['tags']; groups = pool(tags, kept, sides, ilvl, least); out = []
    for (side, group), tiers in groups.items():
        n = len(tiers); pick = sorted({0, n // 2, n - 1}); w = [n - k for k in pick]
        for k, x in zip(pick, w):
            new = written(tiers[k][1]); key = (tuple(l for h in kept for l in h['lines']), tuple(new))
            if key not in cache: cache[key] = worth(with_mods(item, have, kept, new), market)
            out.append((x / sum(w) / len(groups), cache[key], new))
    return out


def redo(item, have, marks, ilvl, least, market, cache, tries=80):
    """Results of replacing several modifiers at once, by trying it out: [(chance, price, what it adds)]"""
    tags, slot, dice = item['tags'], brain.slot_of(item), random.Random(7); kept = [h for h in have if not any(h is x for x in marks)]
    rooms = {s: list(pool(tags, kept, s, ilvl, least).items()) for s in {h['side'] for h in marks}}; out = []
    for _ in range(tries):
        took, new = set(), []
        for h in marks:
            free = [x for x in rooms[h['side']] if x[0][1] not in took]
            if not free: continue
            (_, group), tiers = dice.choice(free); took.add(group); n = len(tiers)
            new.append(written(tiers[dice.choices(range(n), [n - k for k in range(n)])[0]][1]))
        new.sort(key=lambda ls: -max(brain.wanted(l, slot) for l in ls)); lines = [l for ls in new for l in ls]; key = (tuple(l for h in kept for l in h['lines']), tuple(lines))
        if not lines: continue
        if key not in cache: cache[key] = worth(with_mods(item, have, kept, lines), market)
        out.append((1 / tries, cache[key], lines))
    return out


BUY = 'Get %s (about %s). The in-game Currency Exchange sells %s.'
AGAIN = 'Copy the item again with Ctrl+C before you do anything else. I will plan the next step from what you got.'


def alike(v, other, market):
    """v in the currency that other shows in, so the two can be compared at a glance."""
    unit = market.price(other).split()[-1]; n = v * {'Divine': 1, 'Chaos': market.rates['chaos'], 'Exalted': market.rates['exalted']}.get(unit, 0)
    return '%s %s' % (format(round(n) if n >= 10 else round(n, 1), ',.10g'), unit) if n >= .1 else market.price(v)


def orb(name, price, then=''):
    """The steps for one orb, with or without an omen."""
    name, _, omen = name.partition(' with ')
    return [BUY % ('1 %s and 1 %s' % (name, omen) if omen else '1 ' + name, price, 'both' if omen else 'it')] + \
        (['Put the omen in your inventory and right-click it, so it is switched on. Switch any other omens off.'] if omen else []) + \
        ['Right-click the %s, then left-click your item.%s' % (name, ' The omen is used up with it.' if omen else ''), then, AGAIN]


def reforge(name, price, marks):
    lines = [h['lines'][0] for h in marks]; n = len(marks)
    return [BUY % ('%d %s' % (n, name), price, 'it'), 'Take the item off if you are wearing it.',
            'Right-click the %s, left-click your item, then pick this line: "%s". That is the one you give up.' % (name, lines[0])] + \
        (['Do the same with %s: "%s". Mark them all now, because an item can only be reforged once.' % ('the next one' if n == 2 else 'the other two', '" and "'.join(lines[1:]))] if n > 1 else []) + \
        ['Hover the item. %s should now show as a Forgemark. If not, stop: do not reforge it yet.' % ('That line' if n == 1 else 'Those %d lines' % n),
         "Go to a Reforging Bench, like Varric's in Clearfell (Act 1), put the item in and press Reforge. Not the Forgemaster's Bench: that one turns three items into one.",
         '%s, and locked for good.' % ('The marked line comes back as a new random one' if n == 1 else 'The marked lines come back as new random ones'), AGAIN]


SIDE = {'p': 'prefix', 's': 'suffix'}
ESSENCE = [('the Body', r'# to maximum life$', 'maximum Life', ('armour', 'ring')), ('Opulence', r'#% increased rarity of items found$', 'item rarity', ('ring',)),
           ('Haste', r'#% increased attack speed$', 'attack speed', ('weapon',)), ('Abrasion', r'adds # to # physical damage$', 'physical damage', ('weapon',))]
FORGE = {'weapon': ('Crimson Iron', 'Sanguine Iron', 'Sovereign Iron'), 'armour': ('Scarlet Hide', 'Incurable Hide', 'Undying Hide'), 'ring': ('Vermilion Gold', 'Auric Gold', 'Eternal Gold')}
BASIC = 64                  # the plain ones refuse items above this level; the Greater and Perfect ones do not
BONE = {'weapon': 'Jawbone', 'armour': 'Rib', 'ring': 'Collarbone'}


def family(item):
    slot = brain.slot_of(item)
    return 'weapon' if slot in ('weapon', 'quiver') else 'ring' if slot in ('ring', 'amulet') else 'armour' if slot in ('chest', 'helmet', 'gloves', 'boots', 'shield', 'buckler', 'focus', 'belt') else None


def craftable(item):
    return item['class'] in E.CATEGORY and item['class'] not in ('Jewels', 'Charms') and item['rarity'] in ('Normal', 'Magic', 'Rare') and not item['unid'] and family(item) is not None \
        and not any(s in ('Twice Corrupted', 'Corrupted', 'Mirrored', 'Sanctified', 'Unmodifiable') for s in brain.states(item)) and bool(brain.base_of(item)) and bool(mods())


def safe(res):
    """What you can count on getting. A hopeful asking price must never justify spending currency."""
    ask = res['ask'] or 0
    return min(ask, res.get('floor') or ask * .6) if res['verdict'] == E.LOOK else ask


def advised(g, item):
    """Is it worth trying to craft on this now? A plain white base only counts with an item level for the best modifiers."""
    return bool(g) and g['kind'] == 'craft' and (item['rarity'] != 'Normal' or item['ilvl'] >= 80)


def guide(item, market, now, hope=0):
    """now = what it surely sells for as it is, hope = what it might bring (Divine). -> {'title', 'kind': craft / sell / stop, 'lines': [...], 'note'}"""
    try: return _guide(dict(item), market, now or 0, hope or 0)
    except (KeyError, ValueError, IndexError, TypeError, AttributeError, ZeroDivisionError): return None      # an odd item must never break the app


def _guide(item, market, now, hope=0):
    P = market.price; exalt = 1 / market.rates['exalted']; item['tags'] = tags = set(brain.data()[1][brain.base_of(item)])
    def out(kind, title, lines, note='', cost=0, steps=()): return dict(kind=kind, title=title, lines=[l for l in lines if l], note=note, cost=cost or 0, steps=[s for s in steps if s])
    def cost(*names):
        got = [market.stack.get(n) if n != 'Divine Orb' else (1,) for n in names]
        return None if None in got else sum(g[0] for g in got)
    ilvl, fam = item['ilvl'], family(item)
    if item['rarity'] == 'Normal':
        if ilvl < 75: return out('stop', 'Not worth crafting', ['Item level %d is too low for the best modifiers.' % ilvl, 'Look for a base with item level 80 or more.'])
        name = 'Greater Orb of Transmutation'; c = cost(name)
        return out('craft', name, ['It makes the item Magic, with one random modifier.', 'You want %s. If you get something else, stop there. You lose almost nothing.' % likes(item)], cost=c, steps=orb(name, P(c) if c else 'little'))
    have = owned(item, tags)
    if have is None or any(h['group'] is None for h in have if h['kind'] != 'desecrated'):
        return out('stop', 'Need a closer look', ["I can't match every modifier on it.", 'Hover it in game and press Ctrl+Alt+C instead, which copies more detail.'])
    if any('Not revealed yet' in h['lines'] for h in have): return out('craft', 'Reveal it first', ['It has a hidden modifier, so I can not price it yet.'], steps=['Take it to the Well of Souls and put it in.', 'Pick one of the three modifiers. Buyers want %s.' % likes(item), AGAIN])
    limit = 1 if item['rarity'] == 'Magic' else 3
    count = {s: sum(h['side'] == s for h in have) for s in 'ps'}
    if any(v > limit for v in count.values()): return out('stop', 'Need a closer look', ["Some of its lines belong together, and I can't tell which.", 'Hover it in game and press Ctrl+Alt+C instead, which copies more detail.'])
    free = ''.join(s for s in 'ps' if count[s] < limit); base = worth(with_mods(item, have, have, None), market); cache = {}
    now = max(now, exalt * .5); scale = now / base if base else 1
    good = lambda h: any(brain.wanted(l, brain.slot_of(item)) >= 1 and (brain.grade(l, tags) or 0) >= .45 for l in h['lines'])
    keep = [h for h in have if good(h)]
    if item['rarity'] == 'Magic': return magic(item, market, have, keep, free, now, tags, out, cost)
    options = []
    def add(name, orbs, results, how, risk=False, steps=None):
        c = cost(*orbs)
        if c is None or not results: return
        seen = [(p, min(v * scale, now * CAP), new) for p, v, new in results]; seen = [(p, now + (v - now) * TRUST if v > now else v, new) for p, v, new in seen]; enough = max(c, now * .3)
        mean = sum(p * v for p, v, _ in seen); win = sum(p for p, v, _ in seen if v - now >= enough)
        best = {}
        for p, v, new in seen:
            if v - now >= enough: best[plain(new[0])] = max(best.get(plain(new[0]), 0), v)
        options.append(dict(name=name, cost=c, gain=mean - now - c, mean=mean, win=win, how=how, risk=risk, steps=steps(P(c)) if steps else orb(name, P(c)), low=min(v for _, v, _ in seen), best=[t for t, _ in sorted(best.items(), key=lambda x: -x[1])[:3]]))
    run = lambda kept, sides, least=0: spread(item, have, kept, sides, ilvl, least, market, cache)
    fractured = [h for h in have if h['kind'] == 'fractured']; made = any(h['kind'] == 'desecrated' for h in have)
    if free:
        for name, least in (('Exalted Orb', 0), ('Greater Exalted Orb', 35), ('Perfect Exalted Orb', 50)):
            if ilvl >= least: add(name, (name,), run(have, free, least), 'It adds one random modifier and removes nothing.')
        if free == 'ps':
            for s, omen in (('p', 'Omen of Sinistral Exaltation'), ('s', 'Omen of Dextral Exaltation')):
                add('Greater Exalted Orb with ' + omen, ('Greater Exalted Orb', omen), run(have, s, 35), 'The omen makes it add a %s.' % SIDE[s])
        bone = 'Preserved ' + BONE['ring' if brain.slot_of(item) == 'belt' else fam]           # reforging counts a belt as armour, bones count it as jewellery
        if not made: add(bone, (bone,), three(run(have, free)), 'It adds a hidden modifier, and you pick one of three.',
                          steps=lambda c: orb(bone, c)[:-1] + ['Take the item to the Well of Souls, put it in and pick one of the three modifiers. Buyers want %s.' % likes(item), AGAIN])
    movable = [h for h in have if h['kind'] != 'fractured']
    if not free and movable:
        def swap(name, orbs, cands, how, least=0, risk=True, same_side=False):
            if ilvl < least or not cands: return
            got = []
            for h in cands:
                kept = [x for x in have if x is not h]; got += [(p / len(cands), v, new) for p, v, new in run(kept, h['side'], least)]
            add(name, orbs, got, how, risk and any(good(h) for h in cands))
        swap('Greater Chaos Orb', ('Greater Chaos Orb',), movable, 'It removes one random modifier and adds another. It can remove a good one.', 35)
        for s, omen in (('p', 'Omen of Sinistral Erasure'), ('s', 'Omen of Dextral Erasure')):
            swap('Greater Chaos Orb with ' + omen, ('Greater Chaos Orb', omen), [h for h in movable if h['side'] == s], 'The omen makes it remove a %s.' % SIDE[s], 35)
        if all(h['level'] for h in movable):
            lowest = min(h['level'] for h in movable); weak = [h for h in movable if h['level'] == lowest]
            swap('Greater Chaos Orb with Omen of Whittling', ('Greater Chaos Orb', 'Omen of Whittling'), weak, 'The omen makes it remove the lowest level modifier: %s.' % ' or '.join(h['lines'][0] for h in weak[:2]), 35)
    if movable and not fractured and len(have) >= 4 and brain.slot_of(item) != 'quiver':
        bad = sorted((h for h in movable if h['kind'] != 'desecrated' and not good(h)), key=lambda h: -worth(with_mods(item, have, [x for x in have if x is not h], None), market))
        def forge(name, least, n):
                marks = bad[:n]; got = run([x for x in have if x is not marks[0]], marks[0]['side'], least) if n == 1 else redo(item, have, marks, ilvl, least, market, cache)
                add('Reforge with %s%s' % ('%d ' % n if n > 1 else '', name), (name,) * n, got, 'It swaps %s for %s. This is reforging, not rune forging.' % (('the line you mark', 'a random new one') if n == 1 else ('the %d lines you mark' % n, 'random new ones')),
                    steps=lambda c: reforge(name, c, marks))
        kinds = [k for k in zip(FORGE[fam], (0, 35, 50)) if ilvl >= k[1] and (k[1] or ilvl <= BASIC) and cost(k[0]) is not None]
        if bad and kinds:
            for k in kinds: forge(*k, 1)
            top = max(kinds, key=lambda k: next((o['gain'] for o in options if o['name'] == 'Reforge with ' + k[0]), -9e9))         # more lines only with the best kind: trying them out is slow
            for n in range(2, min(3, len(bad)) + 1): forge(*top, n)
    if max(now, hope) >= RISKY: options = [o for o in options if not o['risk']]
    options.sort(key=lambda o: -o['gain'])
    need = max(now * .15, exalt * 3); best = options[0] if options else None
    rough = 'The game hides its real odds, so these are rough.'
    if not best or best['gain'] < need or best['win'] < .05:
        if len(keep) <= 1 and now < exalt * 10: return out('stop', 'Stop here', ['Only %s worth keeping. More currency would cost more than it brings.' % ('one modifier is' if keep else 'nothing is')])
        why = 'The best next step, %s, costs %s and would bring in less than that on average.' % (best['name'], P(best['cost'])) if best else 'It is full, and changing it could ruin a good modifier.'
        if max(now, hope) < E.least(market): return out('stop', 'Stop here', ['It would sell for about 1 Exalted or less, and crafting on it costs more than it brings.'])
        return out('sell', 'Sell it as it is', [why, lock(have, keep, fractured, cost, P)], rough if best else '')
    after = "It can't end up worse than now, so all you risk is the %s." % P(best['cost']) if best['low'] >= now * .95 else 'Worst case it drops to about %s.' % alike(max(best['low'], exalt * .5), now, market)
    return out('craft', best['name'], [best['how'], 'You can count on about %s for it now, and about %s after, on average.' % (P(now), alike(best['mean'], now, market)),
               'About %s to raise the price a lot%s.' % (chance(best['win']), ', best with ' + ', '.join(best['best']) if best['best'] else ''),
               after, lock(have, keep, fractured, cost, P)], rough, best['cost'], best['steps'])


def plain(line):
    """'+58% to Fire Resistance' -> 'fire resistance'"""
    t = re.sub(r'^(adds |#% of )', '', E.template(line).lower()).replace('# to # ', ''); return re.sub(r'^\+?#%? ?(to |increased )?(maximum )?|^level', lambda m: 'level' if m[0] == 'level' else '', t).replace('level of all', 'levels of')


def three(rows):
    """The best of three different offers, from the odds of one."""
    rows = sorted(rows, key=lambda r: r[1]); out, below = [], 0.0
    for p, v, new in rows: out.append(((below + p) ** 3 - below ** 3, v, new)); below += p
    return out


def chance(p): return '%d%% chance' % (5 * round(p * 20)) if p >= .1 else '1 in %d chance' % round(1 / max(p, .01))


def likes(item):
    slot = brain.slot_of(item)
    return {'boots': 'movement speed or life', 'weapon': 'physical damage or skill levels', 'quiver': 'attack speed or skill levels', 'ring': 'rarity, life or resistance', 'amulet': 'skill levels, spirit or life', 'gloves': 'attack speed or life', 'focus': 'energy shield or spell levels'}.get(slot, 'life or resistance')


def lock(have, keep, fractured, cost, P):
    """Locking one modifier in place is a gamble: say what it takes, never push it."""
    can = [h for h in have if h['kind'] != 'desecrated']; c = cost('Fracturing Orb')
    if fractured or len(can) < 4 or len(keep) != 1 or not c: return ''
    return 'Gamble: a Fracturing Orb (%s) locks one random modifier forever. 1 in %d to lock "%s", and then you can reroll the rest.' % (P(c), len(can), keep[0]['lines'][0])


def magic(item, market, have, keep, free, now, tags, out, cost):
    P = market.price
    if not keep: return out('stop', 'Stop here', ['Nothing on it is worth building on. Try another base.'])
    if item['ilvl'] < 65: return out('stop', 'Stop here', ['Item level %d is too low for the best modifiers.' % item['ilvl']])
    first = 'Good start: %s.' % keep[0]['lines'][0]
    if free:
        c = cost('Greater Orb of Augmentation'); return out('craft', 'Greater Orb of Augmentation', [first, 'It adds a %s and removes nothing.' % SIDE[free[0]]], cost=c, steps=orb('Greater Orb of Augmentation', P(c) if c else 'little'))
    taken = {h['group'] for h in have}; room = pool(tags, have, 'ps', item['ilvl'])
    for name, pat, adds, where in ESSENCE:
        full = 'Greater Essence of ' + name; c = cost(full) if family(item) in where else None
        if c is not None and any(re.match(pat, t.replace('+', ''), re.I) for ts in room.values() for _, ls in ts for t, _, _ in ls):
            return out('craft', full, [first, 'It makes the item Rare and adds a stat that is not random.', ], cost=c,
                       steps=[BUY % ('1 ' + full, P(c), 'it'), 'Hover the essence and read it. Use it only if it lists %s for this kind of item. If not, use a Greater Regal Orb.' % adds] + orb(full, '')[1:])
    c = cost('Greater Regal Orb')
    return out('craft', 'Greater Regal Orb', [first, 'It makes the item Rare and adds one random modifier.'], cost=c, steps=orb('Greater Regal Orb', P(c) if c else 'little'))
