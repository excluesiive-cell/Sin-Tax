"""What really sells: how many of each base sell a day, and how many classes use a unique. From poe2fun.com, two pages a day at most.
Their "sold" is an estimate: a listing that is gone may also have been taken down."""
import json, os, re, time, urllib.request
import brain

SITE, DAY = 'https://poe2fun.com/', 86400
PARTS = {'rings': 'accessory', 'amulets': 'accessory', 'belts': 'accessory', 'jewels': 'jewel', **dict.fromkeys(('body-armour', 'boots', 'gloves', 'helmets', 'shields', 'bucklers', 'foci', 'quivers'), 'armour')}      # the rest are weapons
FEW = 10                   # sold a day: fewer than this is not a best seller


def number(v): return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0


def page(name):
    r = urllib.request.Request(SITE + name, headers={'User-Agent': 'Mozilla/5.0 (personal price checker)', 'Accept': 'text/html'})
    with urllib.request.urlopen(r, timeout=30) as f: return f.read(8_000_000).decode('utf-8', 'replace')


def sales(html, league, now):
    """{base: [part, sold a day, {lowest price of the band in Divine: sold that day}]}. Empty when it is for another league or too old."""
    t = html.replace('\\"', '"'); m = re.search(r'"created":(\d+),"league":"([^"]*)"[^\[]{0,80}"overview":(?=\[)', t)
    if not m or m[2] != league or now - int(m[1]) / 1000 > 5 * DAY: return {}
    out = {}
    for x in json.JSONDecoder().raw_decode(t[m.end():])[0]:
        try:
            base, tr = x['base']['en'], x.get('trend') or {}; bands = {int(k): v for k, v in x['counts'].items() if number(v)}
            each = tr['week'] / tr['weekDays'] if number(tr.get('week')) and tr.get('weekDays') else x['total']
            if isinstance(base, str) and number(each): out[base] = [PARTS.get(x['slug'], 'weapon'), round(each), bands]
        except (KeyError, TypeError, ValueError, AttributeError): continue
    return out


def users(html):
    """{unique: how many classes use it}"""
    out = {}
    for x in re.split(r'(?="name":"[^"]+","type":")', html.replace('\\"', '"'))[1:]:
        n, b = re.match(r'"name":"([^"]+)"', x), re.search(r'"use_bd":(?:null|"([^"]*)")', x)
        if b: out[n[1].replace('\\u0026', '&')] = len({v for v in (b[1] or '').split(',') if v.strip()})
    return out


class Demand:
    def __init__(self, path=''):
        self.path, self.league, self.when, self.tried, self.bases, self.uses = path, '', 0, 0, {}, {}
        try:
            with open(path, encoding='utf-8') as f: d = json.load(f)
            bases = {b: [p, n, {int(k): v for k, v in c.items() if number(v)}] for b, (p, n, c) in d['bases'].items() if number(n)}; uses = {k: v for k, v in d['uses'].items() if number(v)}
            if number(d['when']) and d['when'] <= time.time() + 60: self.league, self.when, self.tried, self.bases, self.uses = d['league'], d['when'], d['when'], bases, uses
        except (OSError, ValueError, KeyError, TypeError, AttributeError): pass

    def refresh(self, league, get=page):
        """Once a day, and after trouble not again for six hours. Meant for a background thread. What we had stays when nothing useful comes back."""
        now = time.time()
        if league == self.league and now - self.when < DAY or now - self.tried < DAY / 4: return False
        self.tried = now
        try: bases = sales(get('gearHistory'), league, now); time.sleep(2); uses = users(get('unique'))
        except Exception: return False
        if not bases and not uses: return False
        same = league == self.league
        self.bases, self.uses, self.league, self.when = bases or (self.bases if same else {}), uses or self.uses, league, now
        try:
            with open(self.path + '.new', 'w', encoding='utf-8') as f: json.dump({'league': league, 'when': now, 'bases': self.bases, 'uses': self.uses}, f)
            os.replace(self.path + '.new', self.path)
        except OSError: pass
        return True

    def ready(self, league=None): return time.time() - self.when < 5 * DAY and (league is None or league == self.league)

    def best(self, budget, *parts):
        """The bases that sell most at prices you could reach, best first."""
        if not self.ready(): return []
        reach = lambda c: sum(v for k, v in c.items() if k <= max(1, budget * 2))
        got = [(reach(c), b) for b, (p, n, c) in self.bases.items() if p in parts and n >= FEW and b in brain.data()[1] and not b.startswith('Time-Lost')]          # only what I can read and compare
        return [b for n, b in sorted(got, key=lambda x: -x[0]) if n]

    def sold(self, base):
        """Sold a day, or None when nobody counted."""
        x = self.bases.get(re.sub(r'^(Runeforged|Runemastered|Superior|Exceptional) ', '', base or '')) if self.ready() else None
        return x[1] if x else None

    def classes(self, name): return self.uses.get(name) if self.ready() else None
