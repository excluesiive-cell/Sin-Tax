"""Builds: reads the game's own .build files and Path of Building codes into one simple shape. Nothing here goes online:
poe.ninja and Mobalytics both have a button that gives you one of these two, so there is no need to read their sites."""
import base64, hashlib, json, os, re, time, zlib
import xml.etree.ElementTree as ET

FOLDER = os.path.join(os.path.expanduser('~'), 'Documents', 'My Games', 'Path of Exile 2', 'BuildPlanner')
ASCEND = {'Warrior1': 'Titan', 'Warrior2': 'Warbringer', 'Warrior3': 'Smith of Kitava', 'Witch1': 'Infernalist', 'Witch2': 'Blood Mage', 'Witch3': 'Lich', 'Witch3b': 'Abyssal Lich', 'Sorceress1': 'Stormweaver',
          'Sorceress2': 'Chronomancer', 'Sorceress3': 'Disciple of Varashta', 'Ranger1': 'Deadeye', 'Ranger3': 'Pathfinder', 'Monk1': 'Martial Artist', 'Monk2': 'Invoker', 'Monk3': 'Acolyte of Chayula', 'Mercenary1': 'Tactician',
          'Mercenary2': 'Witchhunter', 'Mercenary3': 'Gemling Legionnaire', 'Huntress1': 'Amazon', 'Huntress2': 'Spirit Walker', 'Huntress3': 'Ritualist', 'Druid1': 'Oracle', 'Druid2': 'Shaman'}
SLOTS = {'Weapon1': 'Weapon', 'Offhand1': 'Off hand', 'Weapon2': 'Weapon, set 2', 'Offhand2': 'Off hand, set 2', 'Helm1': 'Helmet', 'BodyArmour1': 'Body armour', 'Gloves1': 'Gloves', 'Boots1': 'Boots', 'Amulet1': 'Amulet',
         'Ring1': 'Ring 1', 'Ring2': 'Ring 2', 'Ring3': 'Ring 3', 'Belt1': 'Belt', 'Flask1': 'Flasks and charms', 'PassiveJewels1': 'Jewel'}
POB_SLOTS = {'Weapon 1': 'Weapon', 'Weapon 2': 'Off hand', 'Weapon 1 Swap': 'Weapon, set 2', 'Weapon 2 Swap': 'Off hand, set 2', 'Body Armour': 'Body armour'}
ORDER = ['Weapon', 'Off hand', 'Weapon, set 2', 'Off hand, set 2', 'Helmet', 'Body armour', 'Gloves', 'Boots', 'Amulet', 'Ring 1', 'Ring 2', 'Ring 3', 'Belt', 'Flask 1', 'Flask 2', 'Charm 1', 'Charm 2', 'Charm 3', 'Flasks and charms', 'Jewel']
STATS = (('Life', 'Life'), ('EnergyShield', 'Energy shield'), ('Mana', 'Mana'), ('Spirit', 'Spirit'), ('Armour', 'Armour'), ('Evasion', 'Evasion'), ('TotalEHP', 'Effective health'), ('CombinedDPS', 'Damage per second'))
RARITY = {(175, 96, 37): 'unique', (255, 255, 119): 'rare', (136, 136, 255): 'magic', (200, 200, 200): 'normal'}
MOST = 400_000


class Bad(Exception): pass


def cut(v, n): return re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', '', v).strip()[:n] if isinstance(v, str) else ''


def ids(v):
    """The passives a build takes, as the game names or numbers them: what the tree is drawn from."""
    out = [p.get('id') if isinstance(p, dict) else p for p in v[:400]] if isinstance(v, list) else []
    return list(dict.fromkeys(str(p) for p in out if type(p) in (str, int) and re.fullmatch(r'\w{1,60}', str(p), re.A)))[:260]


EARLY = re.compile(r'(?<![\d.])0\.[1-9]\d?(?![\d.]*\s*(?:s\b|sec|%|div|x\b))', re.I)
_tree = []


def on_tree():
    if not _tree:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tree.json'), encoding='utf-8') as f: d = json.load(f)
        _tree.append({str(x).rstrip('_') for n in d['nodes'] for x in n[:2]} | {k.rstrip('_') for k in d['also']})
    return _tree[0]


def old(b):
    """Why a build is from before 1.0, or ''. Build files don't say their version: go by the name, the tree a code was made on, and passives the game has removed."""
    if EARLY.search(b.get('title') or ''): return 'Its name says it is from before 1.0.'
    if (b.get('ver') or '').startswith('0_'): return 'It was made on the passive tree from before 1.0.'
    if re.match(r'[1-9]', b.get('ver') or ''): return ''          # made on a 1.x tree: a passive we don't know is newer, not older
    n = sum(1 for x in b.get('nodes') or [] if x.rstrip('_') not in on_tree())
    return '%d of its passives %s no longer in the game.' % (n, 'is' if n == 1 else 'are') if n else ''


def marks(d):
    """Which passives belong to one weapon set, and what was picked on the attribute ones."""
    d = d if isinstance(d, dict) else {}; return {k: v for k in ('w1', 'w2', 'str', 'dex', 'int') if (v := ids(d.get(k)))}


def gem(id_, names=None):
    """Metadata/Items/Gems/SupportGemMagnifiedEffectTwo -> its name. Names seen in a Path of Building code are the real ones."""
    k = id_.rsplit('/', 1)[-1]
    if names and k in names: return names[k]
    t = re.sub(r'^(Skill|Support)Gem(Ascendancy|Unique)?', '', k)
    t = re.sub(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])', ' ', t); t = re.sub(r'\b(Of|The|On|To|And|In|From|By)\b', lambda m: m[0].lower() if m.start() else m[0], t)
    for a, b in (('Two', 'II'), ('Three', 'III'), ('Four', 'IV'), ('Five', 'V')): t = re.sub(r' %s$' % a, ' ' + b, t)
    return t[:60] or k[:60]


def spans(t):
    """Text with the game's markup, <rgb(1, 2, 3)>{like {this}}, as lines of (text, colour)."""
    lines, colours, i = [['', None]], [None], 0; t = t.replace('\r', '')
    while i < len(t):
        m = re.compile(r'<([a-z]+)(?:\((\d+), ?(\d+), ?(\d+)\))?>\{').match(t, i)
        if m: colours.append(tuple(map(int, m.group(2, 3, 4))) if m[2] else colours[-1]); i = m.end(); continue
        c = t[i]; i += 1
        if c == '}' and len(colours) > 1: colours.pop()
        elif c == '\n': lines.append(['', None])
        else:
            lines[-1][0] += c
            if colours[-1] and c.strip() and not lines[-1][1]: lines[-1][1] = colours[-1]
    return [(a.strip(), b) for a, b in lines if a.strip()]


def level(v):
    if isinstance(v, int): return [v, 100]
    return v if isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) for x in v) else None


def item_of(slot, text, unique, uniques):
    """A slot hint: a whole item (its name is coloured by rarity) or just advice on what to look for."""
    l = spans(text); rar = RARITY.get(l[0][1]) if l else None; name = base = ''
    if unique: name, rar = unique, 'unique'
    if rar and l:
        n = 1
        while rar != 'magic' and n < min(2, len(l)) and l[n][1] == l[0][1]: n += 1
        name = name or l[0][0]; base = l[1][0] if n > 1 else ''; l = l[n:] if not unique or l[0][0].lower() == unique.lower() else l
    if name.lower() in uniques: rar = 'unique'
    return {'slot': slot, 'name': name[:80], 'base': base[:60], 'rarity': rar or '', 'lines': [{'t': a[:200], 'aug': b == (184, 218, 241)} for a, b in l[:24]]}


def from_file(text, names, uniques):
    try: d = json.loads(text.lstrip('\ufeff'))
    except (ValueError, RecursionError): raise Bad('That is not a build file.')
    if not isinstance(d, dict) or not isinstance(d.get('name'), str): raise Bad('That is not a build file.')
    seq = lambda k: [x for x in (d.get(k) if isinstance(d.get(k), list) else [])[:400] if isinstance(x, (str, dict))]
    skills = []
    for s in seq('skills')[:40]:
        s = {'id': s} if isinstance(s, str) else s
        if not isinstance(s.get('id'), str): continue
        sup = [x if isinstance(x, str) else x.get('id') for x in (s.get('support_skills') or [])[:12] if isinstance(x, (str, dict))] if isinstance(s.get('support_skills'), list) else []
        skills.append({'name': gem(s['id'], names), 'note': ' '.join(a for a, _ in spans(cut(s.get('additional_text'), 400)))[:200], 'with': [gem(x, names) for x in sup if isinstance(x, str)], 'level': level(s.get('level_interval'))})
    items = []
    for x in seq('inventory_slots')[:80]:
        if not isinstance(x, dict) or not isinstance(x.get('inventory_id'), str): continue
        k = x['inventory_id']; at = x.get('slot_x') if type(x.get('slot_x')) is int else 0
        slot = ('Flask %d' % (at + 1) if at < 2 else 'Charm %d' % (at - 1)) if k == 'Flask1' and 0 <= at < 5 else SLOTS.get(k) or gem(k)
        i = item_of(slot, cut(x.get('additional_text'), 4000), cut(x.get('unique_name'), 80), uniques); i['level'] = level(x.get('level_interval'))
        if i['name'] or i['lines']: items.append(i)
    asc = cut(d.get('ascendancy'), 40); link = cut(d.get('link'), 300)
    passives = seq('passives'); asc_n = sum(1 for p in passives if (p if isinstance(p, str) else str(p.get('id'))).startswith('Ascendancy'))
    mark = {}
    for p in passives:
        if isinstance(p, dict):
            if p.get('weapon_set') in (1, 2): mark.setdefault('w%d' % p['weapon_set'], []).append(p.get('id'))
            m = re.fullmatch(r'Allocate (Str|Dex|Int)\w+', str(p.get('additional_text') or '').strip())
            if m: mark.setdefault(m[1].lower(), []).append(p.get('id'))
    quest = sum(1 for p in passives if (p if isinstance(p, str) else str(p.get('id'))).startswith('Quest'))
    return {'title': re.sub(r'^Unnamed Build( - Default)?$', 'Unnamed build', cut(d['name'], 100)) or 'Build', 'author': '' if d.get('author') == 'Author' else cut(d.get('author'), 40), 'link': link if re.match(r'https://', link) else '', 'text': ' '.join(a for a, _ in spans(cut(d.get('description'), 1500))),
            'cls': re.sub(r'\d.*$', '', asc), 'ascend': ASCEND.get(asc, ''), 'level': None, 'passives': len(passives) - asc_n - quest, 'ascended': asc_n, 'nodes': ids(passives), 'marks': marks(mark), 'skills': skills, 'items': items, 'stats': [], 'from': 'file'}


def pob_item(t):
    head, lines = [], [x.strip() for x in t.strip().split('\n') if x.strip()]
    rar = lines[0].split(':', 1)[1].strip().lower() if lines and lines[0].startswith('Rarity:') else 'normal'; body = lines[1:]
    while body and len(head) < (2 if rar in ('unique', 'rare', 'relic') else 1) and ':' not in body[0]: head.append(body.pop(0))
    out, skip = [], re.compile(r'(Unique ID|Item Level|LevelReq|Implicits|Limited to|Quality|Sockets|Rune|Radius|Selected Variant|Variant|League|Source|Crafted|Prefix|Suffix|Armour|Evasion|Energy Shield|Ward|Runic Ward|Charm Slots|Spirit|Catalyst|CatalystQuality|Has Alt Variant.*|Requires.*|Class.*)( BasePercentile)?:', re.I)
    for l in body:
        if skip.match(l): continue
        tags = re.findall(r'\{([^}]*)\}', re.match(r'(\{[^}]*\})*', l)[0]); s = re.sub(r'^(\{[^}]*\})*', '', l).strip()
        if s: out.append({'t': s[:200], 'aug': any(x in ('enchant', 'rune') for x in tags)})
    if rar == 'relic': rar = 'unique'
    return {'name': (head[0] if head else '')[:80], 'base': (head[1] if len(head) > 1 else '')[:60], 'rarity': rar if rar in ('unique', 'rare', 'magic', 'normal') else '', 'lines': out[:24]}


def from_code(code, names):
    """A Path of Building code: a squeezed, base64 copy of its save file."""
    code = re.sub(r'\s', '', code)
    try:
        z = zlib.decompressobj(); raw = z.decompress(base64.b64decode(code.replace('-', '+').replace('_', '/') + '=' * (-len(code) % 4), validate=True), 4_000_000)
        if z.unconsumed_tail or b'<!DOCTYPE' in raw or b'<!ENTITY' in raw: raise ValueError
        r = ET.fromstring(raw)
    except (ValueError, zlib.error, ET.ParseError): raise Bad('That code can’t be read. Copy the whole Path of Building code and paste it again.')
    b = r.find('Build')
    if r.tag != 'PathOfBuilding2' or b is None: raise Bad('That code is from Path of Building for the first game.' if r.tag == 'PathOfBuilding' else 'That code can’t be read.')
    found = {}; skills = []; S = r.find('Skills'); sets = S.findall('SkillSet') if S is not None else []
    pick = next((x for x in sets if x.get('id') == S.get('activeSkillSet')), sets[0] if sets else S)
    for s in (pick.findall('Skill') if pick is not None else [])[:60]:
        gems = [g for g in s.findall('Gem') if g.get('enabled') != 'false' and g.get('nameSpec')]
        for g in gems:
            if g.get('gemId'): found[g.get('gemId').rsplit('/', 1)[-1][:80]] = g.get('nameSpec')[:60]
        main = [g for g in gems if 'SupportGem' not in (g.get('gemId') or '')]; sup = [g.get('nameSpec')[:60] for g in gems if 'SupportGem' in (g.get('gemId') or '')]
        if s.get('enabled') == 'false' or not main: continue
        for n, g in enumerate(main): skills.append({'name': g.get('nameSpec')[:60], 'note': 'Level %s' % g.get('level') if re.fullmatch(r'\d+', g.get('level') or '') else '', 'with': sup[:12] if not n else [], 'level': None})
    I = r.find('Items'); by, items = {}, []
    if I is not None:
        by = {x.get('id'): pob_item(x.text or '') for x in I.findall('Item')[:120]}; sets = I.findall('ItemSet'); pick = next((x for x in sets if x.get('id') == I.get('activeItemSet')), sets[0] if sets else I); used = set()
        for s in pick.findall('Slot'):
            i = by.get(s.get('itemId')); n = s.get('name') or ''
            if i and not re.search(r'Set 3|Jewel|Abyssal', n): used.add(s.get('itemId')); items.append({'slot': POB_SLOTS.get(n, n)[:30], **i, 'level': None})
    T = r.find('Tree'); specs = T.findall('Spec') if T is not None else []; on = T.get('activeSpec') if T is not None else '1'
    spec = specs[int(on) - 1] if specs and (on or '').isdigit() and 0 < int(on) <= len(specs) else specs[0] if specs else None; nodes = [n for n in (spec.get('nodes') or '').split(',') if n] if spec is not None else []
    mark = {}
    if spec is not None:
        for w in ('1', '2'):
            for x in spec.iter('WeaponSet' + w): mark['w' + w] = (x.get('nodes') or '').split(',')
        for x in spec.iter('AttributeOverride'):
            for a in ('str', 'dex', 'int'): mark[a] = (x.get(a + 'Nodes') or '').split(',')
        for j in spec.iter('Socket'):
            if j.get('nodeId') in nodes and j.get('itemId') in by and j.get('itemId') not in used: used.add(j.get('itemId')); items.append({'slot': 'Jewel', **by[j.get('itemId')], 'level': None, 'node': j.get('nodeId')})
    st = {x.get('stat'): x.get('value') for x in b.findall('PlayerStat')}; stats = []
    for k, n in STATS:
        try: v = float(st[k])
        except (KeyError, TypeError, ValueError): continue
        if 1 <= v < 1e15: stats.append([n, round(v)])
    asc = cut(b.get('ascendClassName'), 40); asc = '' if asc in ('None', 'nil') else asc; cls = cut(b.get('className'), 40); lv = b.get('level') or ''
    return {'title': ' '.join(x for x in ('Level ' + lv if lv.isdigit() else '', asc or cls) if x) or 'Build', 'author': '', 'link': '', 'text': '', 'cls': cls, 'ascend': asc, 'level': int(lv) if lv.isdigit() and 0 < int(lv) <= 100 else None,
            'ver': cut(spec.get('treeVersion'), 12) if spec is not None else '', 'passives': len(nodes), 'ascended': 0, 'nodes': ids(nodes), 'marks': marks(mark), 'skills': skills[:40], 'items': items[:60], 'stats': stats, 'from': 'pob'}, found


def sound(d):
    """A build another person shared: keep only what a build is made of, whatever else is in there."""
    d = d if isinstance(d, dict) else {}; seq = lambda v, n: [x for x in v[:n] if isinstance(x, dict)] if isinstance(v, list) else []; whole = lambda v, top: v if type(v) is int and 0 <= v <= top else 0
    items = [{'slot': cut(i.get('slot'), 30) or 'Item', 'name': cut(i.get('name'), 80), 'base': cut(i.get('base'), 60), 'rarity': i.get('rarity') if i.get('rarity') in ('unique', 'rare', 'magic', 'normal') else '', 'level': None, 'node': (ids([i.get('node')]) or [''])[0],
              'lines': [{'t': cut(l.get('t'), 200), 'aug': l.get('aug') is True} for l in seq(i.get('lines'), 24)]} for i in seq(d.get('items'), 60)]
    skills = [{'name': cut(s.get('name'), 60) or 'Skill', 'note': cut(s.get('note'), 40), 'with': [cut(x, 60) for x in (s.get('with') if isinstance(s.get('with'), list) else [])[:12] if isinstance(x, str)], 'level': None} for s in seq(d.get('skills'), 40)]
    st = d.get('stats') if isinstance(d.get('stats'), list) else []; names = {n for _, n in STATS}
    return {'title': cut(d.get('title'), 100) or 'Build', 'author': cut(d.get('author'), 40), 'link': '', 'text': '', 'cls': cut(d.get('cls'), 40), 'ascend': cut(d.get('ascend'), 40), 'level': whole(d.get('level'), 100) or None, 'passives': whole(d.get('passives'), 400), 'ascended': whole(d.get('ascended'), 20), 'nodes': ids(d.get('nodes')), 'marks': marks(d.get('marks')), 'ver': cut(d.get('ver'), 12),
            'skills': skills, 'items': items, 'stats': [[x[0], x[1]] for x in st[:12] if isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and x[0] in names and type(x[1]) is int and 0 <= x[1] < 10 ** 15], 'from': 'shared'}


def file_key(f): return 'g' + hashlib.sha256(f.encode()).hexdigest()[:16]


def tidy(b):
    b['items'].sort(key=lambda i: ORDER.index(i['slot']) if i['slot'] in ORDER else 99); return b


class Library:
    """The game's Build Planner folder, read again when a file changes, plus what you added yourself."""
    def __init__(self, home, folder=None):
        self.folder, self.file, self.cache = folder or FOLDER, os.path.join(home, 'builds.json'), {}
        try:
            with open(self.file, encoding='utf-8') as f: d = json.load(f)
            self.mine = [x for x in d['mine'] if isinstance(x, dict) and all(isinstance(x.get(k), str) for k in ('key', 'title', 'ascend')) and isinstance(x.get('items'), list) and isinstance(x.get('skills'), list)]
            self.names = {k: v for k, v in d['names'].items() if isinstance(k, str) and isinstance(v, str)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError): self.mine, self.names = [], {}

    def save(self):
        with open(self.file + '.tmp', 'w', encoding='utf-8') as f: json.dump({'mine': self.mine, 'names': self.names}, f, ensure_ascii=False)
        os.replace(self.file + '.tmp', self.file)

    def game(self, uniques):
        out = []
        try: fs = sorted(e for e in os.listdir(self.folder) if e.lower().endswith('.build'))[:200]
        except OSError: return []
        for f in fs:
            p = os.path.join(self.folder, f)
            try:
                s = os.stat(p); sig = (s.st_mtime_ns, s.st_size, len(self.names), len(uniques)); was = self.cache.get(f)
                if not was or was[0] != sig:
                    if s.st_size > MOST: continue
                    with open(p, encoding='utf-8-sig') as h: b = tidy(from_file(h.read(), self.names, uniques))
                    b.update(key=file_key(f), at=s.st_mtime); self.cache[f] = was = (sig, b)
                out.append(was[1])
            except (OSError, ValueError, Bad): continue
        return out

    def read(self, text, uniques, title='', link=''):
        t = text.strip()
        if not t: raise Bad('Paste a Path of Building code first.')
        if t.startswith('http'): raise Bad('That is a link. Open it, press the copy button next to the Path of Building code there, and paste that.')
        if t.lstrip('\ufeff').startswith('{'): b = from_file(t, self.names, uniques)
        else:
            b, found = from_code(t, self.names)
            self.names.update(found); self.names = dict(list(self.names.items())[-3000:])
        why = old(b) or old({'title': title})
        if why: raise Bad('That build is too old. ' + why + ' Look for one made for 1.0.')
        if cut(title, 100): b['title'] = cut(title, 100)
        if re.match(r'https://(www\.)?(poe\.ninja|mobalytics\.gg|maxroll\.gg|pathofexile2?\.com|pobb\.in)/', link or ''): b['link'] = cut(link, 300)
        b['key'] = 'm' + hashlib.sha256(t.encode()).hexdigest()[:16]; b['at'] = time.time(); return tidy(b)

    def add(self, *a, **k):
        b = self.read(*a, **k); self.mine = [b] + [x for x in self.mine if x['key'] != b['key']][:99]; self.save(); return b

    def drop(self, key): self.mine = [x for x in self.mine if x['key'] != key]; self.save()

    def to_game(self, name, text):
        """Put a .build file where the game looks for it. Never replaces a file that is already there."""
        why = old(from_file(text, {}, ()))
        if why: raise Bad('That build is too old. ' + why + ' Look for one made for 1.0.')
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', name.rsplit('.', 1)[0]).strip(' .')[:80] or 'Build'; os.makedirs(self.folder, exist_ok=True); n = 1
        while True:
            p = os.path.join(self.folder, stem + (' (%d)' % n if n > 1 else '') + '.build')
            try:
                with open(p, 'x', encoding='utf-8') as f: f.write(text.lstrip('\ufeff'))
                return file_key(os.path.basename(p))
            except FileExistsError:
                with open(p, encoding='utf-8-sig') as f:
                    if f.read() == text.lstrip('\ufeff'): return file_key(os.path.basename(p))
                n += 1

    def groups(self, uniques):
        """One build is often several files, one per stage ('ACT 1 - [0.5] Name'). Show it as one build with stages."""
        out = {}
        for b in self.game(uniques) + self.mine:
            stage, _, tail = b['title'].partition(' - '); alone = b['key'][0] == 'm' or not tail or not b['author']
            g = out.setdefault(b['key'] if alone else (b['author'], b['cls'], b['ascend'], bool(EARLY.search(b['title']))), {'title': b['title'] if alone else tail, 'author': b['author'], 'cls': b['cls'], 'ascend': b['ascend'], 'at': 0, 'mine': b['key'][0] == 'm', 'old': '', 'stages': []}); g['old'] = g['old'] or old(b)
            if not alone and len(tail) > len(g['title']): g['title'] = tail
            g['at'] = max(g['at'], b['at']); g['stages'].append({'key': b['key'], 'name': b['title'] if alone else stage, 'n': b['passives']})
        num = lambda s: int((re.search(r'\d+', s['name']) or ['0'])[0])
        for g in out.values():
            st = g['stages']; st.sort(key=lambda s: s['n'])
            for w in ('act', 'day', 'level'):            # Day 2, Day 3, Day 4, even when a later one has fewer passives
                at = [n for n, s in enumerate(st) if re.match(w + r' ?\d', s['name'], re.I)]
                for n, s in zip(at, sorted((st[n] for n in at), key=num)): st[n] = s
            g['title'] = re.sub(r'\s+', ' ', g['title'].replace('Unnamed Build - ', '')).strip() if g['title'] != 'Unnamed Build - Default' else 'Unnamed build'; g['key'] = g['stages'][-1]['key']
        return sorted(out.values(), key=lambda g: -g['at'])

    def find(self, key, uniques): return next((b for b in self.game(uniques) + self.mine if b['key'] == key), None)
