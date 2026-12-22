"""Offline checks for the Linux SmartConfig front end. No radio or sockets."""

import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

setup = runpy.run_path(str(Path(__file__).with_name("wifi-setup.py")))
link = setup["link"]
select = setup["select"]
send = setup["send"]
sample = b"Connected to 00:11:22:33:44:55 (on wlan0)\n\tSSID: Lab AP\n\tfreq: 2437\n"


class SetupTests(unittest.TestCase):
    def test_select_adapter(self):
        with patch.dict(link.__globals__, iw=lambda *a: sample if a else b"Interface wlan0\n"):
            self.assertEqual(select(None)[1][0], b"Lab AP")
            with self.assertRaises(ValueError):
                select("wlan1")
        with patch.dict(
            link.__globals__, iw=lambda *a: sample if a else b"Interface w1\nInterface w2\n"
        ):
            with self.assertRaises(ValueError):
                select(None)
            self.assertEqual(select("w2")[0], "w2")

    def test_wrong_band_or_no_association(self):
        for data in (b"Not connected.", sample.replace(b"2437", b"5240")):
            with patch.dict(link.__globals__, iw=lambda *a, response=data: response):
                self.assertIsNone(link("wlan0"))

    def test_refuse_escaped_ssid(self):
        with (
            patch.dict(link.__globals__, iw=lambda *a: sample.replace(b"Lab AP", b"lab\\x00")),
            self.assertRaises(ValueError),
        ):
            link("wlan0")

    @patch("builtins.print", lambda *args: None)
    @patch("socket.socket")
    @patch("fcntl.ioctl", return_value=bytes(24))
    def test_stops_on_roaming_or_unexpected_packet(self, ioctl, sock):
        udp = sock.return_value.__enter__.return_value
        for current, dest, payload in [
            (None, "224.0.0.251", bytes(20)),
            ("same", "192.0.2.1", bytes(20)),
            ("same", "224.0.0.251", b"bad"),
        ]:
            with (
                patch.dict(send.__globals__, link=lambda d, result=current: result),
                self.assertRaises(ValueError),
            ):
                send("wlan0", "same", [(1, dest, payload)])
        udp.sendto.assert_not_called()


    @patch("builtins.print", lambda *args: None)
    @patch("socket.socket")
    @patch("fcntl.ioctl", return_value=bytes(24))
    def test_roam_during_delay_or_after_send(self, ioctl, sock):
        udp = sock.return_value.__enter__.return_value
        for after in (0, 1):
            udp.reset_mock()
            association = ["same"]
            def roam(*args):
                association[0] = "changed"
            udp.sendto.side_effect = roam
            with (patch.dict(send.__globals__, link=lambda d: association[0]),
                  patch("time.sleep", side_effect=None if after else roam),
                  self.assertRaisesRegex(ValueError, "changed")):
                send("wlan0", "same", [(1000, "224.0.0.251", bytes(20))]*3)
            self.assertEqual(udp.sendto.call_count, after)


if __name__ == "__main__":
    unittest.main()
