"""Offline dashboard tests. Never contact an actual BroadLink device."""
import sqlite3
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import air_web as web


def reply():
    payload = bytearray(52)
    struct.pack_into("<6H", payload, 17, 965, 7, 0, 13, 14, 16)
    return web.packet(3, payload) + bytes(14)


class WebTests(unittest.TestCase):
    def test_home_assistant(self):
        offline = dict(online=False, time=None, pm25=None, co2=None,
                       hcho=None, pm1=None, pm10=None)
        with tempfile.TemporaryDirectory() as tmp, patch('air_web.time.time', return_value=1000):
            history = web.History(Path(tmp)/'test.sqlite')
            self.assertEqual(history.home_assistant(), offline)
            history.rows.append((985, 0, 965, 0.0, None, 16))
            self.assertEqual(history.home_assistant(), offline)
            history.connected = True
            history.last_poll = time.monotonic()
            expected = dict(online=True, time=985, pm25=0, co2=965,
                            hcho=0.0, pm1=None, pm10=16)
            self.assertEqual(history.home_assistant(), expected)
            self.assertEqual(dict(online=True, **history.snapshot(0)['current']), expected)
            for timestamp in (984, 1001):
                history.rows.append((timestamp, 12, 901, .03, 10, 15))
                self.assertEqual(history.home_assistant(), offline)
                self.assertFalse(history.snapshot(0)['online'])

    def test_stalled_poll_after_rollback(self):
        with (tempfile.TemporaryDirectory() as tmp,
              patch("air_web.time.time") as clock,
              patch("air_web.time.monotonic") as tick):
            clock.return_value, tick.return_value = 1000, 100
            path = Path(tmp)/"test.sqlite"
            h = web.History(path)
            with sqlite3.connect(path) as db:
                h._record(db, (1000, *web.decode(reply())))
                for wall, elapsed, online in [(1000, 100, True), (970, 101, False), (1000, 131, False)]:
                    clock.return_value, tick.return_value = wall, elapsed
                    self.assertEqual(h.home_assistant()["online"], online)
                    self.assertEqual(h.snapshot(0)["online"], online)
                h._record(db, (1000, *web.decode(reply())))
                self.assertTrue(h.home_assistant()["online"])

    def test_wire(self):
        self.assertEqual(web.packet(2, bytes(12)).hex(), '1800a5a55a5abbc002000c000000' + '00'*12)
        self.assertEqual(web.decode(reply()), (14, 965, .07, 13, 16))
        for pos in range(66):
            broken = bytearray(reply())
            broken[pos] ^= 1
            with self.assertRaises(ValueError):
                web.decode(broken)
        with self.assertRaises(ValueError):
            web.decode(reply()[:65])

    @patch("air_web.broadlink.hello")
    def test_session_and_identity(self, hello):
        address = "192.0.2.1"
        client = web.Meter(address)
        d = hello.return_value
        d.devtype, d.host, d.is_locked, d.mac = 0x4ec2, (address, 80), False, b'123456'
        d.send_packet.return_value = bytes(56)
        d.decrypt.return_value = b"invalid"
        with self.assertRaises(ValueError):
            client.read()
        self.assertIsNone(client.mac)
        self.assertIsNone(client.device)
        d.auth.reset_mock()
        d.decrypt.return_value = reply()
        self.assertEqual(client.read(), client.read())
        d.auth.assert_called_once()
        d.send_packet.assert_called_with(0x6a, web.packet(2, bytes(12)))
        client.device = None
        d.mac = b'654321'
        with self.assertRaises(ValueError):
            client.read()
        d.mac = b'123456'
        d.is_locked = True
        with self.assertRaises(ValueError):
            client.read()
        d.auth.assert_called_once()

    @patch("air_web.broadlink.hello")
    def test_new_meter_at_same_address(self, hello):
        address = "192.0.2.1"
        device = hello.return_value
        device.devtype, device.host, device.is_locked = 0x4ec2, (address, 80), False
        device.send_packet.return_value = bytes(56)
        device.decrypt.return_value = reply()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.sqlite"
            with sqlite3.connect(path) as db:
                device.mac = b'123456'
                web.History(path)._poll(db, web.Meter(address))
                h = web.History(path)
                device.mac = b'654321'
                meter = web.Meter(address)
                with self.assertRaisesRegex(ValueError, "identity"):
                    h._poll(db, meter)
                self.assertFalse(h.home_assistant()['online'])
                self.assertEqual(len(h.rows), 1)
                device.mac = b'123456'
                h._poll(db, meter)
                self.assertTrue(h.home_assistant()['online'])

    def test_first_poll_under_write_contention(self):
        for competing in (False,True):
            with tempfile.TemporaryDirectory() as tmp, patch('air_web.time.time',return_value=1000) as clock:
                path=Path(tmp)/'history.sqlite'
                h=web.History(path)
                meter=web.Meter('192.0.2.1')
                meter.mac=b'123456'
                meter.read=lambda: web.decode(reply())
                with sqlite3.connect(path,timeout=0) as db, sqlite3.connect(path) as other:
                    other.execute("BEGIN IMMEDIATE")
                    for i in range(4):
                        clock.return_value=1000+i*web.INTERVAL
                        h._poll(db,meter)
                        self.assertEqual(len(h.unpinned),i+1)
                        self.assertFalse(h.rows)
                        self.assertFalse(h.home_assistant()['online'])
                    if competing:
                        other.execute("INSERT INTO identity VALUES(1,?)",(b'654321',))
                    other.commit()
                    with patch.object(meter,'read',side_effect=TimeoutError):
                        with self.assertRaises(ValueError if competing else TimeoutError):
                            h._poll(db,meter)
                    self.assertFalse(h.unpinned)
                    self.assertEqual([r[0] for r in web.History(path).snapshot(0)['rows']],
                                     [] if competing else [1000,1005,1010,1015])

    def test_collector_timeout_under_write_contention(self):
        with tempfile.TemporaryDirectory() as tmp, patch('air_web.time.time',return_value=1000) as clock:
            path=Path(tmp)/'history.sqlite'
            h=web.History(path)
            meter=web.Meter('192.0.2.1')
            meter.mac=b'123456'
            meter.read=lambda: web.decode(reply())
            with h._collector_db() as db, sqlite3.connect(path) as other:
                h._poll(db,meter)
                other.execute("BEGIN IMMEDIATE")
                for i in range(1,4):
                    if i==2:
                        other.rollback()
                        other.execute("BEGIN EXCLUSIVE")
                    clock.return_value+=web.INTERVAL
                    started=time.monotonic()
                    h._poll(db,meter)
                    self.assertLess(time.monotonic()-started,web.INTERVAL/2)
                    self.assertEqual(len(h.pending),i)
                    self.assertTrue(h.home_assistant()['online'])
                    self.assertEqual(h.home_assistant()['time'],clock.return_value)
                other.rollback()
                clock.return_value+=web.INTERVAL
                h._poll(db,meter)
                self.assertFalse(h.pending)
            self.assertEqual([r[0] for r in web.History(path).snapshot(0)['rows']],list(range(1000,1021,5)))

    def test_pinned_poll_during_write_contention(self):
        with tempfile.TemporaryDirectory() as tmp, patch('air_web.time.time',return_value=1000) as clock:
            path=Path(tmp)/'history.sqlite'
            h=web.History(path)
            meter=web.Meter('192.0.2.1')
            meter.mac=b'123456'
            meter.read=lambda: web.decode(reply())
            with sqlite3.connect(path,timeout=0) as db, sqlite3.connect(path) as other:
                h._poll(db,meter)
                other.execute("BEGIN IMMEDIATE")
                clock.return_value=1005
                h._poll(db,meter)
                self.assertEqual(h.home_assistant()['time'],1005)
                self.assertEqual(len(h.pending),1)
                other.rollback()
                with patch.object(meter,'read',side_effect=TimeoutError):
                    with self.assertRaises(TimeoutError):
                        h._poll(db,meter)
                self.assertFalse(h.pending)
                self.assertEqual([r[0] for r in web.History(path).snapshot(0)['rows']],[1000,1005])
                clock.return_value=1010
                h._poll(db,meter)
                self.assertFalse(h.pending)
            self.assertEqual([r[0] for r in web.History(path).snapshot(0)['rows']],[1000,1005,1010])

    def test_clock_recovery(self):
        with tempfile.TemporaryDirectory() as tmp, patch('air_web.time.time') as clock:
            path = Path(tmp)/"test.sqlite"
            now = 200000
            clock.return_value = now
            h = web.History(path)
            values = web.decode(reply())
            with sqlite3.connect(path) as db:
                h._record(db, (now, *values))
                clock.return_value = now - web.DAY
                self.assertEqual(h.snapshot(0)['rows'], [])
                h = web.History(path)
                self.assertEqual(h.snapshot(0)['rows'], [])
                h._record(db, (now - web.DAY, *values))
                self.assertEqual(db.execute("SELECT count(*) FROM samples").fetchone()[0], 2)
                clock.return_value = now + 5
                h._record(db, (now + 5, *values))
                self.assertEqual([r[0] for r in h.snapshot(0)['rows']], [now, now + 5])

    def test_forward_jump(self):
        with (tempfile.TemporaryDirectory() as tmp,
              patch('air_web.time.time') as clock,
              patch('air_web.time.monotonic') as tick):
            path = Path(tmp)/"test.sqlite"
            now = 200000
            clock.return_value, tick.return_value = now, 0
            h = web.History(path)
            values = web.decode(reply())
            with sqlite3.connect(path) as db:
                h._record(db, (now, *values))
                tick.return_value = web.CLOCK_GRACE + 1
                clock.return_value = now + 2 * web.DAY
                h._record(db, (clock.return_value, *values))
                h = web.History(path)
                h._record(db, (clock.return_value + 5, *values))
                clock.return_value = now + 10
                h._record(db, (clock.return_value, *values))
                self.assertEqual([r[0] for r in h.snapshot(0)['rows']], [now, now + 10])
                tick.return_value += web.DAY + 1
                clock.return_value += web.DAY + 1
                h._record(db, (clock.return_value, *values))
                self.assertFalse(db.execute('SELECT 1 FROM samples WHERE t=?',(now,)).fetchone())

    def test_retry_after_future_clock(self):
        with (tempfile.TemporaryDirectory() as tmp,
              patch('air_web.time.time',return_value=200000) as clock,
              patch('air_web.time.monotonic',return_value=0) as tick):
            path=Path(tmp)/'history.sqlite'
            h=web.History(path)
            values=web.decode(reply())
            with sqlite3.connect(path) as db:
                h._record(db,(200000,*values))
                h._record(db,(200000,*values))
                db.execute("""CREATE TEMP TRIGGER fail BEFORE INSERT ON samples
                           BEGIN SELECT RAISE(ABORT,'storage unavailable'); END""")
                clock.return_value,tick.return_value=400000,5
                h._record(db,(400000,*values))
                db.execute('DROP TRIGGER fail')
                clock.return_value,tick.return_value=200310,310
                h._flush(db)
                h._record(db,(200310,*values))
                for table in ('samples','superseded'):
                    self.assertTrue(db.execute(f'SELECT 1 FROM {table} WHERE t=200000').fetchone())
                self.assertEqual([r[0] for r in h.snapshot(0)['rows']],[200000,200310])

    def test_retry_before_clock_reload(self):
        with tempfile.TemporaryDirectory() as tmp, patch('air_web.time.time',return_value=1100) as clock:
            path=Path(tmp)/'history.sqlite'
            h=web.History(path)
            with sqlite3.connect(path) as db:
                h._record(db,(1100,8,710,.04,5,11))
                clock.return_value=1000
                db.execute("""CREATE TEMP TRIGGER fail BEFORE INSERT ON samples
                           BEGIN SELECT RAISE(ABORT,'storage unavailable'); END""")
                h._record(db,(1000,9,715,.05,6,12))
                self.assertEqual(len(h.pending),1)
                self.assertEqual(h.home_assistant()['pm25'],9)
                db.execute('DROP TRIGGER fail')
                clock.return_value=1005
                h._record(db,(1005,10,720,.06,7,13))
                self.assertFalse(h.pending)
            for history in (h,web.History(path)):
                self.assertEqual([r[:2] for r in history.snapshot(0)['rows']],[(1000,9),(1005,10)])

    def test_rollback_collision(self):
        with tempfile.TemporaryDirectory() as tmp, patch('air_web.time.time') as clock:
            path = Path(tmp)/"test.sqlite"
            clock.return_value = 1000
            h = web.History(path)
            with sqlite3.connect(path) as db:
                for t, pm in [(1000, 9), (1005, 10), (1000, 11), (1010, 12)]:
                    clock.return_value = t
                    h._record(db, (t, pm, 800, .05, 0, 0))
                self.assertEqual(list(db.execute("SELECT t,pm25 FROM superseded")), [(1000, 9)])
                self.assertEqual([r[:2] for r in web.History(path).snapshot(0)['rows']],
                                 [(1000, 11), (1005, 10), (1010, 12)])

    def test_overlapping_hour(self):
        now = 200000
        with tempfile.TemporaryDirectory() as tmp, patch('air_web.time.time',return_value=now):
            path = Path(tmp)/"test.sqlite"
            web.History(path)
            with sqlite3.connect(path) as db:
                times = list(range(now-web.DAY, now+1, 5))+list(range(now-3598, now, 5))
                db.executemany("INSERT INTO samples VALUES(?,?,?,?,?,?)",
                               [(t, 9, 600, .04, 7, 11) for t in times])
            h = web.History(path)
            self.assertEqual([r[0] for r in h.snapshot(0)['rows']], sorted(times)[1:])

    def test_replaced_reading(self):
        with tempfile.TemporaryDirectory() as tmp, patch('air_web.time.time',return_value=1000):
            path = Path(tmp)/"test.sqlite"
            h = web.History(path)
            with sqlite3.connect(path) as db:
                h._record(db, (1000, *web.decode(reply())))
                old = h.snapshot(0)
                self.assertEqual(h.snapshot(1000,old['revision'])['rows'], [])
                h._record(db, (1000, 77, 800, .05, 0, 0))
                fresh = h.snapshot(1000,old['revision'])
                self.assertNotEqual(fresh['revision'], old['revision'])
                self.assertEqual(fresh['rows'], [(1000, 77, 800, .05, 0, 0)])
                self.assertEqual(fresh['current']['pm25'], h.home_assistant()['pm25'])

    def test_history(self):
        now = int(time.time())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.sqlite"
            web.History(path)
            with sqlite3.connect(path) as db:
                db.executemany("INSERT INTO samples VALUES(?,?,?,?,?,?)",
                               [(now+i, *web.decode(reply())) for i in (-86410, -5, 0, 200)])
            history = web.History(path)
            self.assertIsNone(history.snapshot(0)['current'])
            self.assertEqual(len(history.snapshot(0)['rows']), 2)
            history.connected = True
            history.last_poll = time.monotonic()
            self.assertEqual(history.snapshot(0)['current']['pm25'], 14)
            self.assertEqual(len(history.snapshot(now-5)['rows']), 1)
            with patch('air_web.time.time', return_value=now+20):
                self.assertIsNone(history.snapshot(now)['current'])


if __name__ == '__main__':
    unittest.main()
