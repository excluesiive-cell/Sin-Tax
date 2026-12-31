"""Automatic sales: talks to the Chrome add-on (this PC only) and watches the game log for Ange's "Sold it!".
The add-on asks here every minute whether to check; the pacing below keeps well inside the site's limit
of 15 history checks per 3 hours."""
import http.server, json, os, queue, re, string, threading, time

PORT = int(os.environ.get('SINTAX_PORT', 47813))
GAP, IDLE, SPAN, MOST = 15 * 60, 60 * 60, 3 * 3600, 12     # after a sale, otherwise, and at most MOST per SPAN
SOLD = re.compile(rb'\] Ange: (?:Sold it!|I have a buyer!|Shipment\.\.\. sent!|Good news)')


class Pace:
    def __init__(self, asked=(), until=0):
        self.lock, self.asked, self.until, self.sale, self.ok = threading.Lock(), list(asked), until, 0, True

    def due(self, now):
        """Is it time for a check? A yes counts as one, so a crash can only make this slower."""
        with self.lock:
            self.asked = [t for t in self.asked if now - SPAN < t <= now]
            last = max(self.asked, default=0)
            wait = GAP if self.sale > last or not self.ok else IDLE
            if now < self.until or len(self.asked) >= MOST or now - last < wait: return False
            self.asked.append(now); return True

    def result(self, status, retry, state, now):
        """What the site said, with its own count of recent checks (hits:period:lockout, ...)."""
        with self.lock:
            self.ok = status == 200
            if status == 429: self.until = max(self.until, now + max(retry, 3600))
            for part in state.split(','):
                n = part.split(':')
                if len(n) == 3 and all(x.isdigit() for x in n):
                    if int(n[2]): self.until = max(self.until, now + int(n[2]))
                    elif int(n[1]) >= 3600 and int(n[0]) >= MOST: self.until = max(self.until, now + 3600)


def serve(league, pace, inbox, port=None, jobs=None, who=None):
    """Answers only this PC, and only callers with our header, which web pages can't send here. None if the port is taken."""
    port = port or PORT

    class H(http.server.BaseHTTPRequestHandler):
        timeout = 10
        def log_message(self, *a): pass
        def ours(self): return self.headers.get('X-Sin-Tax') == '1' and self.headers.get('Host') == '127.0.0.1:%d' % port
        def reply(self, code, d=None):
            b = json.dumps(d or {}).encode()
            self.send_response(code); self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            if self.ours() and self.path == '/ask' and jobs is not None:      # the add-on waits here for something to look up
                inbox.put({'waiting': True})
                j, ask, end = None, False, time.time() + 20
                while j is None and not ask and time.time() < end:
                    ask = bool(who and who.is_set())           # also asks now and then: are you signed in?
                    if ask: who.clear(); break
                    try: j = jobs.get(timeout=.5)
                    except queue.Empty: pass
                try: self.reply(200, {'job': j, 'who': ask})
                except OSError:
                    if j: jobs.put(j)
                return
            if not self.ours() or self.path != '/next': return self.reply(403)
            go = pace.due(time.time())
            inbox.put({'hello': True})
            self.reply(200, {'league': league(), 'go': go})
        def do_POST(self):
            if not self.ours() or self.path not in ('/sales', '/found', '/who'): return self.reply(403)
            try:
                n = int(self.headers.get('Content-Length') or 0)
                if not 0 < n <= 20_000_000: return self.reply(413)
                d = json.loads(self.rfile.read(n))
                if not isinstance(d, dict): raise ValueError
                if self.path == '/who':
                    if isinstance(d.get('signed'), bool): inbox.put({'signed': d['signed']})
                    return self.reply(200, {'ok': True})
                if self.path == '/found': inbox.put({'found': d}); return self.reply(200, {'ok': True})
                if d.get('checked'):
                    num = lambda v: int(v) if isinstance(v, (int, float)) and 0 <= v < 1e6 else 0
                    pace.result(num(d.get('status')), num(d.get('retry')), str(d.get('state') or ''), time.time())
            except (ValueError, OSError, RecursionError): return self.reply(400)
            inbox.put(d); self.reply(200, {'ok': True})

    class Server(http.server.ThreadingHTTPServer): allow_reuse_address, daemon_threads = False, True
    try: s = Server(('127.0.0.1', port), H)
    except OSError: return None
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def find_log():
    """The game's own log, wherever Steam or the standalone game put it; the most recent one wins."""
    found = []
    for d in string.ascii_uppercase:
        for mid in ('SteamLibrary\\steamapps\\common', 'Steam\\steamapps\\common', 'Program Files (x86)\\Steam\\steamapps\\common',
                    'Program Files (x86)\\Grinding Gear Games', 'Games\\Steam\\steamapps\\common'):
            p = '%s:\\%s\\Path of Exile 2\\logs\\Client.txt' % (d, mid)
            try: found.append((os.path.getmtime(p), p))
            except OSError: pass
    return max(found)[1] if found else None


class Log:
    """Reads only what the game adds from now on."""
    def __init__(self, path):
        self.path, self.at = path, None

    def sold(self):
        try:
            size = os.path.getsize(self.path)
            if self.at is None or size < self.at: self.at = size; return False
            if size == self.at: return False
            with open(self.path, 'rb') as f: f.seek(max(self.at, size - 1_000_000)); new = f.read()
            cut = new.rfind(b'\n') + 1       # a half-written line waits for next time
            self.at = size - len(new) + cut if len(new) <= size - self.at else size
            return bool(SOLD.search(new[:cut]))
        except (OSError, TypeError): return False
