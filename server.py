#!/usr/bin/env python3
# William Gordon, 2026. MIT licence, see LICENSE.
"""Stand-in for api.smiirl.com, so a Smiirl counter shows a number you choose.

Standard library only, Python 3.9+. To try it without a counter, run simulate_counter.py.

Protocol (ESP32 firmware smiirl_2.0.7-1, plain HTTP). The reply shapes follow
jonpulsifer/infra apps/smiirl/main.go, a working stand-in, byte for byte where the
firmware cares:
  GET  /number                   the firmware's INTERNET CHECK: must be exactly {"number":1} (12 bytes).
                                 Anything else and the counter thinks it is offline (setup mode, silence).
  GET  /v1.0/<mac>/<key>         bootstrap -> where to poll
  POST /v1.0/<mac>/<key>/status  status report -> the bootstrap document + "status":true
  GET  /<mac>/number             the DISPLAY value, long poll (held up to 12 s, wakes on change)
  GET  /v1.0/register/<mac>      {"result":true}
  anything else on the api host  200 {"api":"front"}
Display: five drums of 12 flaps: 0-9, "a" (blank), "b" (stripes). Cells are right-aligned with
leading blanks (302 = "aa302"). A value whose cells are only leading blanks + digits is sent as an
int; anything with a blank or stripe after the first digit is sent as a string ("24b00" = 24, stripes, 00).
Every change turns each drum a full revolution; a new value that arrives mid-turn leaves the drums
offset, so different values are sent at least SETTLE seconds apart.

Set it:  curl 'http://<server>:8077/set?n=1234'   or  curl 'http://<server>:8077/set?cells=24b00'
State:   curl http://<server>:8077/api/state
Don't open the counter's own web pages casually: the counter stops polling until it
restarts. Calibration is the exception (see docs/setup-real-counter.md).
"""
import json, os, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

# Where state and logs live. Defaults to this folder; tests point it at a temp folder.
DATA = os.environ.get("SMIIRL_DATA_DIR") or os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(DATA, "number.json")
LOG = os.path.join(DATA, "requests.log")
TRACE = os.path.join(DATA, "trace.log")  # every counter request, one short line each
PORT = int(os.environ.get("SMIIRL_PORT", "8077"))
# Listens on this machine only unless told otherwise. A real counter needs SMIIRL_BIND=0.0.0.0.
BIND = os.environ.get("SMIIRL_BIND", "127.0.0.1")
# Optional. If set, /set needs &token=... to match. There is no other protection on /set.
TOKEN = os.environ.get("SMIIRL_TOKEN", "")
MAX_BODY = 64 * 1024        # a status report is a few hundred bytes
MAX_LOG = 1_000_000         # bytes; each log keeps one older copy (.1) and starts again
HOLD = float(os.environ.get("SMIIRL_HOLD", "12"))      # seconds a display poll waits for a change
SETTLE = float(os.environ.get("SMIIRL_SETTLE", "10"))  # minimum seconds between two different values sent (drums must finish turning)
INTERVAL = 20
DIGITS = 5
API_HOST = "api.smiirl.com"

MAC = r"[0-9a-f]{12}"
CELLS_RE = re.compile(r"[0-9ab]{%d}" % DIGITS)
cond = threading.Condition()
log_lock = threading.Lock()


def clean(text, limit=200):
    """Make something a stranger sent safe to put in a log: one line, printable, short."""
    text = text[:limit]
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in text)


def append(path, line):
    """Add a line to a log. When the file gets big, keep it as .1 and start a new one."""
    with log_lock:
        try:
            if os.path.exists(path) and os.path.getsize(path) > MAX_LOG:
                os.replace(path, path + ".1")
            with open(path, "a") as f:
                f.write(line + "\n")
        except OSError:
            pass


def cells_of(n):
    d = str(max(0, min(10 ** DIGITS - 1, int(n))))
    return "a" * (DIGITS - len(d)) + d


def wire(cells):
    """What goes in {"number": ...}: an int unless a blank or stripe sits after the first digit."""
    # 00042 has to go as a string too, or the counter would blank the leading zeros.
    m = re.fullmatch(r"(a*)(0|[1-9][0-9]*)", cells)
    return int(m[2]) if m else cells


def load():
    try:
        j = json.load(open(STATE))
        c = j.get("cells") or cells_of(j.get("number", 0))
        return c if CELLS_RE.fullmatch(c) else cells_of(0)
    except FileNotFoundError:
        return cells_of(0)
    except Exception as e:
        print(f"could not read {STATE} ({e}); starting from 0", file=sys.stderr, flush=True)
        return cells_of(0)


cells = load()


def save(c):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"cells": c, "number": wire(c), "at": time.strftime("%Y-%m-%d %H:%M:%S")}, f)
    os.replace(tmp, STATE)


def set_cells(c):
    """Save first, then show. If the disk write fails the number on the counter stays as it was."""
    global cells
    with cond:
        save(c)
        cells = c
        cond.notify_all()
    return c


PAGE = """<!doctype html><meta name=viewport content="width=device-width">
<title>Counter</title><body style="font:16px -apple-system;margin:3em;max-width:26em">
<h1 style="font-size:64px;margin:0;font-variant-numeric:tabular-nums;letter-spacing:.08em">{shown}</h1>
<p style="color:#666">cells {cells} (a = blank, b = stripes) · last counter poll: {seen} · last sent: {sent}</p>
<form action=/set><input name=n type=number min=0 max=99999 style="font-size:20px;width:8em">
{token_box}<button style="font-size:20px">Set</button></form>"""
TOKEN_BOX = '<input name=token type=password placeholder=token style="font-size:20px;width:8em"> ' 

last_seen = "never"
last_poll_logged = 0.0
# These two assume one counter. A second counter polling the same server would share them.
last_sent = None       # cells last sent to the counter's display poll
last_change_at = 0.0   # when a different value was last sent


def shown(c):
    return c.replace("a", " ").replace("b", "═")


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 30               # seconds a connection may sit silent before it is dropped

    def version_string(self):
        return "nginx"         # what Smiirl's own server says; kept the same in case the firmware looks

    def log_message(self, fmt, *a):
        pass

    def trace(self, reply):
        if self.client_address[0] == "127.0.0.1" or self.path.startswith(("/set", "/api/state")):
            return
        append(TRACE, f'{time.strftime("%m-%d %H:%M:%S")} {self.command} {clean(self.path)} -> {reply}')

    def note(self, code, body=b"", quiet=False):
        global last_poll_logged
        if quiet:  # routine counter polls: one log line every 10 minutes
            if time.time() - last_poll_logged < 600:
                return
            last_poll_logged = time.time()
        path = re.sub(r"token=[^&]*", "token=...", self.path)  # keep the token out of the log
        line = f'{time.strftime("%Y-%m-%d %H:%M:%S")} {self.client_address[0]} ' \
               f'{self.command} {clean(self.headers.get("Host", "-"), 80)}{clean(path)} -> {code}'
        if body:
            line += " body=" + clean(body[:300].decode("utf-8", "replace"), 300)
        append(LOG, line)
        print(line, flush=True)

    def send(self, code, obj=None, html=None, body_in=b"", quiet=False):
        # like the cloud: compact JSON, no trailing newline, explicit Content-Length, same Content-Type
        data = html.encode() if html is not None else json.dumps(obj, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8" if html is not None else "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True
        self.trace(data[:60].decode("utf-8", "replace") if html is None else "html")
        self.note(code, body_in, quiet)

    def bootstrap(self, mac):
        return {"result": True, "v": "smiirl_2.0.7-1", "attribute": "number",
                "url": f"http://{self.headers.get('Host', API_HOST)}/{mac}/number", "interval": INTERVAL, "code": 200}

    def api_host(self):
        return self.headers.get("Host", "").split(":")[0] == API_HOST

    def do_GET(self):
        global last_seen, last_sent, last_change_at
        u = urlparse(self.path)
        p = u.path
        if p == "/number":  # internet check: exactly {"number":1}
            return self.send(200, {"number": 1}, quiet=True)
        if m := re.fullmatch(rf"/v1\.0/({MAC})/([0-9a-f]+)", p):
            return self.send(200, self.bootstrap(m[1]), quiet=True)  # asked about once a minute
        if re.fullmatch(rf"/v1\.0/register/({MAC})", p):
            return self.send(200, {"result": True})
        if re.fullmatch(rf"/({MAC})/number", p):  # the display value
            last_seen = time.strftime("%H:%M:%S")
            with cond:
                if last_sent == cells:  # nothing new: hold, wake on a change
                    cond.wait_for(lambda: cells != last_sent, timeout=HOLD)
                c = cells
            if c != last_sent:  # let the drums finish the last turn before a new value
                wait = SETTLE - (time.time() - last_change_at)
                if wait > 0:
                    time.sleep(wait)
                c = cells
            changed = c != last_sent
            if changed:
                last_sent, last_change_at = c, time.time()
            return self.send(200, {"number": wire(c)}, quiet=not changed)
        if p == "/set":
            q = parse_qs(u.query)
            # The counter never calls /set. Refusing it on the api hostname means a web page
            # can't change the number by linking to http://api.smiirl.com/set on a network
            # where that name points here.
            if self.api_host():
                return self.send(404, {"result": False})
            if TOKEN and q.get("token", [""])[0] != TOKEN:
                return self.send(403, {"error": "token missing or wrong"})
            try:
                if "cells" in q:
                    c = q["cells"][0].strip().lower()
                    if not CELLS_RE.fullmatch(c):
                        raise ValueError
                else:
                    c = cells_of(q["n"][0])
            except Exception:
                return self.send(400, {"error": "use /set?n=0..99999 or /set?cells=5 of 0-9ab"})
            try:
                set_cells(c)
            except OSError as e:
                return self.send(500, {"error": f"could not save the number: {e.strerror}"})
            if "text/html" in self.headers.get("Accept", ""):
                return self.page()
            return self.send(200, {"cells": c, "number": wire(c)})
        if p == "/api/state":
            return self.send(200, {"cells": cells, "number": wire(cells), "last_poll": last_seen, "last_sent": last_sent})
        if self.api_host():
            return self.send(200, {"smiirl": "api"} if p == "/" else {"api": "front"})
        if p == "/":
            return self.page()
        self.send(404, {"result": False})

    def page(self):
        return self.send(200, html=PAGE.format(shown=shown(cells), cells=cells, seen=last_seen, sent=last_sent,
                                               token_box=TOKEN_BOX if TOKEN else ""))

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            return self.send(413, {"result": False})
        body = self.rfile.read(length)
        if m := re.fullmatch(rf"/v1\.0/({MAC})/([0-9a-f]+)/status", urlparse(self.path).path):
            return self.send(200, dict(self.bootstrap(m[1]), status=True), body_in=body, quiet=True)
        if self.api_host():
            return self.send(200, {"api": "front"}, body_in=body)
        self.send(404, {"result": False}, body_in=body)


def tls_watch(port=443):
    """Log (never answer) HTTPS attempts, with the hostname from the TLS hello."""
    import socket
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind((BIND, port))
    except OSError as e:
        print(f"443 watch off: {e}", flush=True)
        return
    s.listen(8)
    while True:
        try:
            c, a = s.accept()
            c.settimeout(3)
            hello = c.recv(2048)
            c.close()
        except OSError:
            continue
        sni = re.findall(rb"[a-z0-9][a-z0-9.-]{3,}\.[a-z]{2,}", hello)
        name = clean(sni[0].decode("ascii", "replace"), 80) if sni else "-"
        line = f'{time.strftime("%Y-%m-%d %H:%M:%S")} {a[0]} TLS:443 sni={name} bytes={len(hello)}'
        append(LOG, line)
        print(line, flush=True)


if __name__ == "__main__":
    if os.environ.get("SMIIRL_TLS_WATCH") == "1":
        threading.Thread(target=tls_watch, daemon=True).start()
    srv = ThreadingHTTPServer((BIND, PORT), H)
    srv.daemon_threads = True
    print(f"Counter server on {BIND}:{PORT}, showing {cells}. Log: {LOG}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
