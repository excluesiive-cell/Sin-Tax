"""Shrinks the official PoE 2 passive tree to what Sin Tax draws.   python tools/tree.py data.json
data.json comes from github.com/grindinggear/poe2-skilltree-export. Run again after a patch changes the tree."""
import json, os, re, sys
d = json.load(open(sys.argv[1], encoding='utf-8')); N = d['nodes']; O = d['skillOverrides']
def say(s):
    s = re.sub(r'\[([^\[\]|]*)\|([^\[\]]*)\]', r'\2', s); s = re.sub(r'\[([^\[\]]*)\]', r'\1', s); s = re.sub(r'<\w+>', '', s)
    return re.sub(r'[{}]', '', s)
def stats(v):
    out = [x for s in v.get('stats', []) for x in say(s).split('\n')]
    if v.get('variantEffects'): out += ['One of: ' + '; '.join(', '.join(say(s) for s in e.get('stats', [])) for e in v['variantEffects'])]
    g = v.get('grantedSkill')
    if g and not any('kill' in s for s in out): out.append('Grants Skill: ' + say(g.get('typeLine') or ''))
    return out
real = {k: v for k, v in N.items() if v.get('id') and v.get('name')}
nodes, at = [], {}
for k, v in real.items():
    kind = 6 if 'classStartIndex' in v or v.get('isAscendancyStart') else 2 if v.get('isKeystone') else 3 if v.get('isJewelSocket') else 4 if v.get('isMastery') else 1 if v.get('isNotable') else 5 if v.get('isGenericAttribute') else 0
    loose = not v['in'] and not v['out'] and kind != 4          # quest rewards and anoints: not joined to anything
    at[k] = len(nodes); nodes.append([int(v['skill']), v['id'], say(v['name']), round(v['x']), round(v['y']), 7 if loose else kind, stats(v), v.get('ascendancyId') or '', (v.get('unlockConstraint') or {}).get('ascendancy', '')])
edges = []
for k, v in real.items():
    con = {c['to']: c for c in v.get('connections', [])}
    for o in v['out']:
        if o not in at or v.get('hideConnection') or real[o].get('hideConnection') or (v.get('ascendancyId') or '') != (real[o].get('ascendancyId') or '') or 4 in (nodes[at[k]][5], nodes[at[o]][5]): continue
        w, c = real[o], con.get(o); e = [at[k], at[o]]
        if c and 'orbitX' in c: e += [round(c['orbitX']), round(c['orbitY'])]
        elif not c and w['group'] == v['group'] and w['orbit'] == v['orbit'] and v['orbit']: g = d['groups'][str(v['group'])]; e += [round(g['x']), round(g['y'])]
        edges.append(e)
start, asc, swap, also = {}, {}, {}, {}
for v in real.values():
    for i in v.get('classStartIndex', []): start[d['classes'][i]['name']] = at[str(v['skill'])]
have = {n[7] for n in nodes}
def swaps(name, pairs):
    if not pairs: return
    swap[name] = {}
    for base, new in pairs.items():
        if base in at and str(new) in O: o = O[str(new)]; swap[name][at[base]] = [say(o['name']), stats(o)]; also[o['id']] = also[str(new)] = at[base]
for c in d['classes']:
    swaps(c['name'], c.get('overridePairs'))
    for a in c['ascendancies']:
        if a.get('name'): asc[a['name']] = [a['id'] if a['id'] in have else a['id'].rstrip('b'), c['name']]; swaps(a['name'], a.get('overridePairs'))
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'engine', 'tree.json')
json.dump({'nodes': nodes, 'edges': edges, 'start': start, 'asc': asc, 'swap': swap, 'also': also}, open(out, 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, separators=(',', ':'))
print(len(nodes), 'passives', len(edges), 'lines', len(asc), 'ascendancies', '%d KB' % (os.path.getsize(out) // 1024))
left = {m for n in nodes for s in n[6] + [n[2]] for m in re.findall(r'[\[\]{}<>|]', s)}; print('markup left:', left or 'none')
