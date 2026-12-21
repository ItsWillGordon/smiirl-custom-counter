# William Gordon, 2026. MIT licence, see LICENSE.
"""The pretend counter talking to the real server, end to end, plus the feeder's parsing."""
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "examples"))

import feed  # noqa: E402
import simulate_counter as sim  # noqa: E402
from test_server import load_server  # noqa: E402


class Display(unittest.TestCase):
    def test_ints_are_padded_with_blanks(self):
        self.assertEqual(sim.cells_from_wire(1234), "a1234")
        self.assertEqual(sim.cells_from_wire(0), "aaaa0")

    def test_strings_pass_through(self):
        self.assertEqual(sim.cells_from_wire("24b00"), "24b00")

    def test_rubbish_is_refused(self):
        with self.assertRaises(ValueError):
            sim.cells_from_wire("hello!")

    def test_drawing_shows_blanks_and_stripes(self):
        middle = sim.draw("a2b40").splitlines()[1]
        self.assertEqual(middle, "│   │ │ 2 │ │ ≡ │ │ 4 │ │ 0 │")


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.s = load_server(cls.tmp.name)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), cls.s.H)
        cls.httpd.daemon_threads = True
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.counter = sim.Counter(cls.url, timeout=5)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def test_counter_boots_then_shows_what_was_set(self):
        self.assertTrue(self.counter.internet_check())
        doc = self.counter.bootstrap()
        self.assertEqual(self.counter.poll_path, f"/{sim.DEVICE_ID}/number")
        self.assertEqual(doc["interval"], 20)
        self.assertTrue(self.counter.report_status()["status"])
        self.assertTrue(feed.send(self.url, 1234))
        self.assertEqual(self.counter.poll(), "a1234")

    def test_feeder_value_reaches_the_display(self):
        self.counter.bootstrap()
        number = feed.read_number([sys.executable, "-c", "print('counting...'); print('1,482')"])
        feed.send(self.url, number)
        self.assertEqual(self.counter.poll(), "a1482")


class Feeder(unittest.TestCase):
    def test_a_plain_number_on_the_last_line_is_read(self):
        self.assertEqual(feed.parse_number("42\n"), 42)
        self.assertEqual(feed.parse_number("warming up\n12,345\n\n"), 12345)

    def test_anything_that_could_be_misread_is_refused(self):
        for text in ("", "nothing here", "-5", "3.7", "2026-12-21", "42 open tickets", "123456", "1,23"):
            self.assertIsNone(feed.parse_number(text), text)

    def test_failed_command_gives_nothing(self):
        self.assertIsNone(feed.read_number([sys.executable, "-c", "raise SystemExit(1)"]))
        self.assertIsNone(feed.read_number(["/no/such/command"]))


if __name__ == "__main__":
    unittest.main()
