"""Turns an item from the trade site into the text the game copies, so the rest of Sin Tax can read it like one of your own."""
import re
import engine as E

ODD = {'Staff': 'Staves', 'Quarterstaff': 'Quarterstaves', 'Focus': 'Foci', 'Tablet': 'Tablet'}


def kind(d):
    """The game's name for this kind of item, like Rings. '' if I don't know it."""
    if str(d.get('b', '')).startswith('Waystone'): return 'Waystones'
    k = d['p'][0][0] if d.get('p') else ''
    return next((x for x in (ODD.get(k), k, k + 's') if x in E.CATEGORY or x == 'Tablet'), '')


def ranged(line, spans):
    """+26% to Cold Resistance, [[26, 30]] -> +26(26-30)% to Cold Resistance"""
    if len(re.findall(E.NUM, line)) != len(spans): return line
    left = iter(spans)
    def put(m):
        a, b = (abs(x) for x in next(left)); return m[0] if a == b else '%s(%s-%s)' % (m[0], format(a, '.10g'), format(b, '.10g'))
    return re.sub(E.NUM, put, line)


def text(d):
    """-> the copied text, or '' when this is nothing I can judge."""
    try:
        c = kind(d)
        if not c or d.get('x') or d.get('u') or d.get('r') not in ('Normal', 'Magic', 'Rare'): return ''
        out = ['Item Class: ' + c, 'Rarity: ' + d['r']] + [n for n in (d.get('n'), d['t']) if n] + ['--------']
        props = [(p, v, a) for p, v, a in d['p'] if v]
        out += ['%s: %s%s' % (p, v, ' (augmented)' if a else '') for p, v, a in props] + ['--------'] * bool(props)
        q = {k: v for k, v in d.get('q') or []}
        if q: out += ['Requires: ' + ', '.join('Level %s' % v if k == 'Level' else '%s %s' % (v, k) for k, v in q.items()), '--------']
        if d.get('s'): out += ['Sockets: ' + 'S ' * d['s'], '--------']
        out += ['Item Level: %d' % d['l'], '--------']
        first = [m for m in d['m'] if m[0] in ('rune', 'enchant', 'implicit')]; rest = [m for m in d['m'] if m not in first]
        for how, line, tier, name, level, spans in first:
            line = line.split('\n')[0].strip()
            if how == 'implicit': out += ['{ Implicit Modifier }', ranged(line, spans)]
            else: out.append('%s (%s)' % (line, how))
        if first: out.append('--------')
        for how, line, tier, name, level, spans in rest:
            side = {'P': 'Prefix', 'S': 'Suffix'}.get(tier[:1])
            if side: out.append('{ %s%s Modifier "%s" (Tier: %s) }' % (how.capitalize() + ' ' if how != 'explicit' else '', side, name.replace('"', ''), tier[1:]))
            for part in line.split('\n'): out.append(ranged(part, spans) + ('' if side or how == 'explicit' else ' (%s)' % how))
        if d.get('c'): out += ['--------', 'Corrupted']
        return '\n'.join(out)
    except (KeyError, ValueError, TypeError, IndexError, AttributeError): return ''


def item(d):
    """-> the item as if you had copied it, or None"""
    t = text(d) if isinstance(d, dict) else ''
    return E.parse(t) if t else None
