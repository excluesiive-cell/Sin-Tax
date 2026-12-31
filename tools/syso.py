"""Make rsrc_windows_amd64.syso from scratch: the exe's icon, version details and manifest. No outside tools needed.
usage: syso.py out.syso VERSION manifest.xml 16=icon.png 32=icon.png ..."""
import struct, sys
out, ver, man = sys.argv[1:4]; pngs = [(int(a.split('=')[0]), open(a.split('=')[1], 'rb').read()) for a in sys.argv[4:]]
pad = lambda b, n=4: b + b'\0' * (-len(b) % n)
def node(key, val=b'', text=False, kids=()):
    h = pad(b'\0' * 6 + (key + '\0').encode('utf-16-le')) + val
    for k in kids: h = pad(h) + k
    return struct.pack('<HHH', len(h), len(val) // 2 if text else len(val), 1 if text else 0) + h[6:]
s = lambda k, v: node(k, (v + '\0').encode('utf-16-le'), True)
a, b = map(int, ver.split('.')); ms = a << 16 | b
fixed = struct.pack('<13I', 0xFEEF04BD, 0x10000, ms, 0, ms, 0, 0x3F, 0, 0x40004, 1, 0, 0, 0)
strings = {'CompanyName': 'Sin Tax (fan project)', 'FileDescription': 'Sin Tax', 'FileVersion': ver + '.0.0', 'InternalName': 'SinTax', 'OriginalFilename': 'Sin Tax.exe', 'ProductName': 'Sin Tax', 'ProductVersion': ver + '.0.0', 'LegalCopyright': 'Not affiliated with Grinding Gear Games'}
version = node('VS_VERSION_INFO', fixed, kids=[node('StringFileInfo', kids=[node('040904B0', kids=[s(*x) for x in strings.items()])]), node('VarFileInfo', kids=[node('Translation', struct.pack('<HH', 0x409, 0x4B0))])])
group = struct.pack('<HHH', 0, 1, len(pngs)) + b''.join(struct.pack('<BBBBHHIH', n & 255, n & 255, 0, 0, 1, 32, len(p), i + 1) for i, (n, p) in enumerate(pngs))
tree = [(3, [(i + 1, p) for i, (_, p) in enumerate(pngs)]), (14, [(1, group)]), (16, [(1, version)]), (24, [(1, open(man, 'rb').read())])]
size = 16 + 8 * len(tree) + sum(16 + 8 * len(r) for _, r in tree) + sum(24 * len(r) for _, r in tree); ents = size; size += 16 * sum(len(r) for _, r in tree)
d1, d2, d3, ent, data, rel = b'', b'', b'', b'', b'', []
dirh = lambda n: struct.pack('<IIHHHH', 0, 0, 0, 0, 0, n)
o2 = 16 + 8 * len(tree); o3 = o2 + sum(16 + 8 * len(r) for _, r in tree); d1 = dirh(len(tree)); k = 0
for t, rows in tree:
    d1 += struct.pack('<II', t, 0x80000000 | (o2 + len(d2))); d2 += dirh(len(rows))
    for name, blob in rows:
        d2 += struct.pack('<II', name, 0x80000000 | (o3 + len(d3))); d3 += dirh(1) + struct.pack('<II', 0x409, ents + 16 * k)
        rel.append(ents + 16 * k); ent += struct.pack('<IIII', size + len(data), len(blob), 0, 0); data += pad(blob, 8); k += 1
raw = d1 + d2 + d3 + ent + data; p = 60; r = p + len(raw); sym = r + 10 * len(rel)
f = struct.pack('<HHIIIHH', 0x8664, 1, 0, sym, 1, 0, 0) + struct.pack('<8sIIIIIIHHI', b'.rsrc', 0, 0, len(raw), p, r, 0, len(rel), 0, 0x40000040) + raw
f += b''.join(struct.pack('<IIH', x, 0, 3) for x in rel) + struct.pack('<8sIhHBB', b'.rsrc', 0, 1, 0, 3, 0) + struct.pack('<I', 4)
open(out, 'wb').write(f)
