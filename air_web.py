"""Read-only local HTTP dashboard for a LIFAair LAM01. No cloud account."""
import argparse
import collections
import http.server
import ipaddress
import json
import os
from pathlib import Path
import sqlite3
import struct
import threading
import time
from urllib.parse import urlsplit, parse_qs

import broadlink
from broadlink import exceptions

ROOT = Path(__file__).resolve().parent
ASSETS = {
    "/": ("text/html; charset=utf-8", ROOT / "web/index.html"),
    "/app.js": ("text/javascript; charset=utf-8", ROOT / "web/app.js"),
    "/style.css": ("text/css; charset=utf-8", ROOT / "web/style.css"),
    "/sky.png": ("image/png", ROOT / "dashboard/assets/glitch-sky.png"),
}
INTERVAL = 5
DAY = 86400
CLOCK_GRACE = 300
FIELDS = ("time", "pm25", "co2", "hcho", "pm1", "pm10")


def packet(op, payload):
    """BroadLink length prefix and the LAM01 USART4 frame (see RE.md)."""
    body = struct.pack("<HI", op, len(payload)) + payload
    prefix = b"\xa5\xa5ZZ"
    check = (0xbeaf + sum(prefix) + sum(body)) & 65535
    return struct.pack("<H4sH", len(body) + 6, prefix, check) + body


def decode(raw):
    # The 64-byte reply starts after a little-endian length. Ignore transport padding.
    if len(raw) < 66 or raw[:66] != packet(3, raw[14:66]):
        raise ValueError("Invalid status frame")
    co2, hcho, _, pm1, pm25, pm10 = struct.unpack_from("<6H", raw, 31)
    return (pm25 if pm25 != 65535 else None, co2 if 400 <= co2 <= 4999 else None,
            hcho / 100 if hcho != 65535 else None,
            pm1 if pm1 != 65535 else None, pm10 if pm10 != 65535 else None)


class Meter:
    def __init__(self, address):
        self.address = address
        self.device = self.mac = None

    def read(self):
        d = self.device
        if d is None:
            d = broadlink.hello(self.address, timeout=3)
            if d.devtype != 0x4ec2 or d.host[0] != self.address or d.is_locked:
                raise ValueError("Expected an unlocked LIFAair 0x4ec2")
            if self.mac is not None and d.mac != self.mac:
                raise ValueError("Meter identity changed")
            d.auth()
        response = d.send_packet(0x6a, packet(2, bytes(12)))
        exceptions.check_error(response[34:36])
        values = decode(d.decrypt(response[56:]))
        self.mac, self.device = bytes(d.mac), d
        return values


class History:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.connected = False
        self.last_poll = None
        # A single collector retries failed transactions in acquisition order.
        # Bound memory to one day of polls even if storage stays unavailable.
        self.pending = collections.deque(maxlen=DAY // INTERVAL + 1)
        self.unpinned = collections.deque(maxlen=self.pending.maxlen)
        self.revision = time.time_ns()
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS identity (id INTEGER PRIMARY KEY CHECK(id=1), mac BLOB NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS samples (t INTEGER PRIMARY KEY, pm25, co2, hcho, pm1, pm10)")
            db.execute("CREATE TABLE IF NOT EXISTS superseded (t INTEGER, pm25, co2, hcho, pm1, pm10)")
            db.execute("CREATE INDEX IF NOT EXISTS superseded_time ON superseded(t)")
            identity = db.execute("SELECT mac FROM identity WHERE id=1").fetchone()
            self.identity = identity[0] if identity else None
            now = int(time.time())
            self.stable_since = time.monotonic()
            self.clock_offset = now - self.stable_since
            self._reload(db, now)

    def _reload(self, db, now):
        # A PC can boot with an incorrect clock. Keep newer rows on disk
        # and rejoin them on a successful poll once the clock catches up.
        self.revisit = db.execute("SELECT MIN(t) FROM samples WHERE t > ?", (now,)).fetchone()[0]
        self.rows = collections.deque(db.execute(
            "SELECT * FROM samples WHERE t BETWEEN ? AND ? ORDER BY t", (now - DAY, now)
        ))

    def _record(self, db, row, acquired=None):
        now = row[0]
        # Never purge a whole history on startup or a single NTP jump.
        # Let the wall clock settle relative to the monotonic clock first.
        tick = time.monotonic() if acquired is None else acquired
        if abs(now - tick - self.clock_offset) > INTERVAL:
            self.stable_since = tick
            self.clock_offset = now - tick
            self.revisit = now
        with self.lock:
            if self.rows and now <= self.rows[-1][0]:
                self.revision += 1
                self.revisit = now
                while self.rows and self.rows[-1][0] >= now:
                    self.rows.pop()
            while self.rows and self.rows[0][0] < now - DAY:
                self.rows.popleft()
            self.rows.append(row)
            self.last_poll = tick
            self.connected = True
        if len(self.pending) == self.pending.maxlen:
            print("Storage backlog full. Dropping oldest unsaved reading.", flush=True)
        self.pending.append(row)
        if acquired is None:
            self._flush(db, fresh_tick=tick)

    def _flush(self, db, fresh_tick=None):
        if not self.pending:
            return
        now = self.pending[-1][0]
        try:
            with db:
                # Keep the old value when a wall-clock correction reuses a
                # second. The UI shows the latest poll for each timestamp.
                for pending in self.pending:
                    db.execute("INSERT INTO superseded SELECT * FROM samples WHERE t=?", (pending[0],))
                    db.execute("INSERT OR REPLACE INTO samples VALUES(?,?,?,?,?,?)", pending)
                # A queued timestamp may come from an earlier clock jump.
                # Only a fresh acquisition can authorize retention cleanup.
                if fresh_tick is not None and fresh_tick - self.stable_since >= CLOCK_GRACE:
                    db.execute("DELETE FROM superseded WHERE t < ?", (now - DAY,))
                    db.execute("DELETE FROM samples WHERE t < ?", (now - DAY,))
            self.pending.clear()
            if fresh_tick is not None and self.revisit is not None and now >= self.revisit:
                with self.lock:
                    self._reload(db, now)
                    self.revision += 1
        except sqlite3.Error:
            print("Could not save reading. Check local storage.", flush=True)

    def _pin(self, db):
        # Never publish readings before the database confirms their MAC.
        mac = self.unpinned[0][0]
        try:
            with db:
                db.execute("INSERT OR IGNORE INTO identity VALUES(1,?)", (mac,))
                saved = db.execute("SELECT mac FROM identity WHERE id=1").fetchone()
        except sqlite3.Error:
            if len(self.unpinned) == 1:
                print("Awaiting storage to confirm meter identity.", flush=True)
            return
        self.identity = saved[0]
        if self.identity != mac:
            self.unpinned.clear()
            raise ValueError("Meter identity changed")
        while self.unpinned:
            _, row, acquired = self.unpinned.popleft()
            self._record(db, row, acquired)
        self._flush(db)

    def _poll(self, db, meter):
        # Retry storage even when the next network request fails.
        self._flush(db)
        if self.unpinned:
            self._pin(db)
        # Keep collecting from the same device during first-use contention.
        expected = self.unpinned[0][0] if self.unpinned else self.identity
        if expected is not None and meter.mac != expected:
            meter.device = None
            meter.mac = expected
        values = meter.read()
        row = (int(time.time()), *values)
        if self.identity is None:
            if expected is not None and bytes(meter.mac) != expected:
                raise ValueError("Meter identity changed")
            if len(self.unpinned) == self.unpinned.maxlen:
                print("Identity backlog full. Dropping oldest unconfirmed reading.", flush=True)
            self.unpinned.append((bytes(meter.mac), row, time.monotonic()))
            if expected is None:
                self._pin(db)
        elif self.identity != bytes(meter.mac):
            raise ValueError("Meter identity changed")
        else:
            self._record(db, row)

    def _collector_db(self):
        # A poll can attempt two writes. Leave the sampling interval available
        # for the meter and retry locked transactions on the next pass.
        return sqlite3.connect(self.path, timeout=0.1)

    def collect(self, meter):
        db = self._collector_db()
        failures = 0
        while True:
            start = time.monotonic()
            try:
                self._poll(db, meter)
                failures = 0
            except (OSError, sqlite3.Error, exceptions.BroadlinkException, ValueError, IndexError, struct.error) as error:
                if not failures:
                    print("Meter unavailable:", type(error).__name__, flush=True)
                failures += 1
                with self.lock:
                    self.connected = False
                meter.device = None
            delay = min(60, INTERVAL * (1 << min(failures, 4)))
            time.sleep(max(0.1, delay - (time.monotonic() - start)))

    def _fresh_row(self, now):
        """Caller holds self.lock. Never present a restored or stale row as live."""
        latest = self.rows[-1] if self.rows else None
        if (self.connected and latest and 0 <= now - latest[0] <= 15
                and self.last_poll is not None and 0 <= time.monotonic() - self.last_poll <= 15):
            return latest
        return None

    def home_assistant(self):
        with self.lock:
            latest = self._fresh_row(int(time.time()))
        # Stable keys let templates report missing values independently of zero.
        return {"online": latest is not None, **dict(zip(FIELDS, latest or (None,) * len(FIELDS)))}

    def snapshot(self, since, revision=None):
        now = int(time.time())
        with self.lock:
            latest = self._fresh_row(now)
            version = str(self.revision)
            if revision is not None and revision != version:
                since = 0
            rows = []
            for row in reversed(self.rows):
                if row[0] <= max(since, now - DAY):
                    break
                if row[0] <= now:
                    rows.append(row)
        return dict(now=now, revision=version, online=latest is not None, current=dict(zip(FIELDS, latest)) if latest else None,
                    fields=FIELDS, rows=rows[::-1])


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get("Host") not in self.server.hosts:
            self.send_error(403)
            return
        try:
            path = urlsplit(self.path)
        except ValueError:
            self.send_error(400)
            return
        if path.path in ("/api/ha", "/api/readings"):
            if path.path == "/api/ha":
                data = self.server.history.home_assistant()
            else:
                try:
                    query = parse_qs(path.query)
                    since = int(query.get("since", ["0"])[0])
                except ValueError:
                    self.send_error(400)
                    return
                data = self.server.history.snapshot(since, query.get("revision", [None])[0])
            body = json.dumps(data, separators=(",", ":")).encode()
            mime = "application/json"
        elif path.path in ASSETS:
            mime, file = ASSETS[path.path]
            body = file.read_bytes()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)


class Server(http.server.ThreadingHTTPServer):
    def __init__(self, address, port, history):
        self.network = ipaddress.IPv4Interface(address)
        self.history = history
        self.hosts = {f"{self.network.ip}:{port}"}
        if self.network.ip.is_loopback:
            self.hosts.add(f"localhost:{port}")
        super().__init__((str(self.network.ip), port), Handler)

    def verify_request(self, request, client_address):
        request.settimeout(8)
        return ipaddress.IPv4Address(client_address[0]) in self.network.network


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("meter", type=ipaddress.IPv4Address)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--lan", type=ipaddress.IPv4Interface, help="Also serve this private host address/prefix")
    args = parser.parse_args()
    if not args.meter.is_private or not 1024 <= args.port <= 65535:
        parser.error("Use a local meter address and a port between 1024 and 65535.")
    private_nets = [ipaddress.IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
    if args.lan and (args.lan.network.prefixlen < 16 or
                     not any(args.lan.network.subnet_of(n) for n in private_nets)):
        parser.error("Use a private LAN address with a /16 or smaller network.")
    os.umask(0o077)
    private = ROOT / ".private"
    private.mkdir(exist_ok=True, mode=0o700)
    history = History(private / f"air-{args.meter}.sqlite")
    servers = [Server("127.0.0.1/32", args.port, history)]
    if args.lan:
        servers.append(Server(args.lan, args.port, history))
    threading.Thread(target=history.collect, args=(Meter(str(args.meter)),), daemon=True).start()
    for server in servers:
        print("Serving http://%s:%d/" % server.server_address, flush=True)
    for server in servers[1:]:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    servers[0].serve_forever()


if __name__ == "__main__":
    main()
