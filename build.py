"""Builds "Sin Tax.exe": page + engine + its own Python in one file.   python build.py [--cloud http://127.0.0.1:PORT key] [--out name.exe]"""
import json, os, re, shutil, struct, subprocess, sys, zipfile, zlib
os.chdir(os.path.dirname(os.path.abspath(__file__))); A = sys.argv[1:]
PY = os.path.dirname(os.path.realpath(sys._base_executable)); E = os.path.abspath('tools/esbuild.exe')
rd = lambda p: open(p, encoding='utf-8').read(); run = lambda c, **k: subprocess.run(c, check=True, **k)
VERSION = re.search(r'appVersion = "([\d.]+)"', rd('shell/main.go'))[1]
c = json.loads(rd('cloud/config.json')); url, key = c['url'], c['publishable_key']
if '--cloud' in A: url, key = A[A.index('--cloud') + 1:][:2]
assert not key.startswith('sb_secret') and 'service_role' not in key, 'never build a secret key in'
out = A[A.index('--out') + 1] if '--out' in A else 'Sin Tax.exe'

def small(text, kind): return subprocess.run([E, '--minify', '--loader=' + kind, '--charset=utf8', '--log-level=warning'] + (['--target=chrome110'] if kind == 'js' else []), input=text, capture_output=True, text=True, encoding='utf-8', check=True).stdout
js = '\n'.join(rd('ui/' + f) for f in ('cloud.js', 'app.js', 'hideout.js', 'tree.js') if os.path.exists('ui/' + f)); fill = lambda t: t.replace('__CLOUD_URL__', url).replace('__CLOUD_KEY__', key).replace('__VERSION__', VERSION)
js = small(fill(js), 'js').replace('</script', '<\\/script'); css = small(''.join(rd('ui/' + f) for f in ('app.css', 'hideout.css') if os.path.exists('ui/' + f)), 'css')
page = fill(rd('ui/index.html')).replace('/*CSS*/', css).replace('/*JS*/', js)
open('shell/index.release.html', 'w', encoding='utf-8', newline='\n').write(page)

# the engine and the Python it runs on. Fixed dates, so the same content always gives the same package.
def add(z, path, name):
    i = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)); i.compress_type = zipfile.ZIP_DEFLATED
    with open(path, 'rb') as f: z.writestr(i, f.read(), compresslevel=9)
def walk(root, skip):
    for d, ds, fs in os.walk(root):
        ds[:] = sorted(x for x in ds if not skip(x))
        for f in sorted(fs):
            if not skip(f): yield os.path.join(d, f)
with zipfile.ZipFile('shell/engine.zip', 'w') as z:
    for f in ('python.exe', next(x for x in os.listdir(PY) if re.fullmatch(r'python3\d+\.dll', x)), 'python3.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt'): add(z, PY + '/' + f, 'python/' + f)
    gone = {'__pycache__', 'site-packages', 'test', 'tests', 'idlelib', 'ensurepip', 'turtledemo', 'sqlite3', 'venv', 'pydoc_data', 'tkinter', 'lib2to3', 'turtle.py', '_sqlite3.pyd', 'sqlite3.dll', '_tkinter.pyd'}
    skip = lambda n: n in gone or n.startswith(('_test', 'tcl8', 'tk8', 'tcl9', 'tk9', 'zlib1.dll.tk')) or n.endswith('.pyc')
    for d in ('DLLs', 'Lib'):
        for p in walk(PY + '/' + d, skip): add(z, p, 'python/' + os.path.relpath(p, PY).replace('\\', '/'))
    for p in walk('engine', skip): add(z, p, p.replace('\\', '/'))
    for p in walk('addon', skip): add(z, p, p.replace('\\', '/'))
ico = open('sintax.ico', 'rb').read(); n = struct.unpack_from('<H', ico, 4)[0]; got = {}
for i in range(n):
    w, *_, size, off = struct.unpack_from('<BBBBHHII', ico, 6 + 16 * i); got[w or 256] = ico[off:off + size]
print('icon sizes', sorted(got), 'png' if all(v[:4] == b'\x89PNG' for v in got.values()) else 'NOT PNG')
for s in (16, 32, 48, 256):
    if s in got: open('shell/icon%d.png' % s, 'wb').write(got[s])
run([sys.executable, 'tools/syso.py', 'shell/rsrc_windows_amd64.syso', VERSION, 'tools/app.manifest'] + ['%d=shell/icon%d.png' % (s, s) for s in (16, 32, 48, 256) if s in got])
run(['go', 'vet', '.'], cwd='shell'); run(['go', 'build', '-trimpath', '-buildvcs=false', '-ldflags', '-H windowsgui -s -w', '-o', '../' + out, '.'], cwd='shell', env={**os.environ, 'CGO_ENABLED': '0'})
print(out, VERSION, '%.1f MB' % (os.path.getsize(out) / 1e6), 'page %d KB' % (len(page) // 1024), 'engine %.1f MB' % (os.path.getsize('shell/engine.zip') / 1e6))
