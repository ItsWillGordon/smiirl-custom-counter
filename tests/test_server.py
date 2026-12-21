# William Gordon, 2026. MIT licence, see LICENSE.
"""Tests for the stand-in server: display encoding and the replies the firmware depends on."""
import importlib
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

MAC = "0123456789ab"  # made-up device id
KEY = "0" * 12  # placeholder: the firmware sends a key here and nothing checks it


def load_server(tmp):
    """Import server.py with its state in a temp folder and short timings."""
    os.environ.update(SMIIRL_DATA_DIR=tmp, SMIIRL_HOLD="0.2", SMIIRL_SETTLE="0")
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    sys.modules.pop("server", None)
    return importlib.import_module("server")


class Encoding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.s = load_server(cls.tmp.name)

    def test_numbers_are_right_aligned_with_blanks(self):
        self.assertEqual(self.s.cells_of(302), "aa302")
        self.assertEqual(self.s.cells_of(0), "aaaa0")

    def test_numbers_are_clamped_to_five_digits(self):
        self.assertEqual(self.s.cells_of(123456), "99999")
        self.assertEqual(self.s.cells_of(-4), "aaaa0")

    def test_plain_numbers_go_on_the_wire_as_ints(self):
        self.assertEqual(self.s.wire("aa302"), 302)
        self.assertEqual(self.s.wire("aaaa0"), 0)

    def test_leading_zeros_are_kept(self):
        # As an int the counter would blank them.
        self.assertEqual(self.s.wire("00042"), "00042")

    def test_blank_or_stripe_after_a_digit_goes_as_a_string(self):
        self.assertEqual(self.s.wire("24b00"), "24b00")
        self.assertEqual(self.s.wire("1a2a3"), "1a2a3")


class Protocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.s = load_server(cls.tmp.name)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), cls.s.H)
        cls.httpd.daemon_threads = True
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def get(self, path, host=None):
        req = urllib.request.Request(self.base + path, headers={"Host": host} if host else {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_internet_check_is_exactly_twelve_bytes(self):
        # Anything else and the counter decides it is offline.
        code, body = self.get("/number")
        self.assertEqual((code, body), (200, b'{"number":1}'))

    def test_bootstrap_tells_the_counter_where_to_poll(self):
        code, body = self.get(f"/v1.0/{MAC}/{KEY}", host="api.smiirl.com")
        doc = json.loads(body)
        self.assertEqual(code, 200)
        self.assertEqual(doc["url"], f"http://api.smiirl.com/{MAC}/number")
        self.assertEqual((doc["result"], doc["attribute"]), (True, "number"))

    def test_status_report_is_acknowledged(self):
        req = urllib.request.Request(self.base + f"/v1.0/{MAC}/{KEY}/status", data=b"{}", method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertTrue(json.loads(r.read())["status"])

    def test_set_then_display_poll_returns_the_value(self):
        self.assertEqual(self.get("/set?n=1234")[0], 200)
        self.assertEqual(json.loads(self.get(f"/{MAC}/number")[1]), {"number": 1234})

    def test_cells_with_stripes_are_sent_as_a_string(self):
        self.get("/set?cells=24b00")
        self.assertEqual(json.loads(self.get(f"/{MAC}/number")[1]), {"number": "24b00"})

    def test_unchanged_value_is_held_then_repeated(self):
        self.get("/set?n=77")
        first = json.loads(self.get(f"/{MAC}/number")[1])
        started = time.time()
        again = json.loads(self.get(f"/{MAC}/number")[1])  # nothing new, so the poll is held
        self.assertEqual(first, again)
        self.assertGreaterEqual(time.time() - started, 0.15)  # SMIIRL_HOLD is 0.2 in tests

    def test_bad_input_is_rejected(self):
        self.assertEqual(self.get("/set?cells=nope!")[0], 400)
        self.assertEqual(self.get("/set")[0], 400)

    def test_the_value_is_saved_and_read_back_at_start(self):
        self.get("/set?n=4321")
        with open(os.path.join(self.tmp.name, "number.json")) as f:
            self.assertEqual(json.load(f)["cells"], "a4321")
        self.assertEqual(self.s.load(), "a4321")  # what a fresh start would show

    def test_register_and_other_api_paths_answer_like_the_cloud(self):
        self.assertEqual(json.loads(self.get(f"/v1.0/register/{MAC}")[1]), {"result": True})
        self.assertEqual(json.loads(self.get("/anything", host="api.smiirl.com")[1]), {"api": "front"})

    def test_server_header_is_just_nginx(self):
        with urllib.request.urlopen(self.base + "/number", timeout=5) as r:
            self.assertEqual(r.headers["Server"], "nginx")

    def test_set_is_refused_on_the_api_hostname(self):
        # Otherwise any web page could change the number on a network that points the name here.
        self.get("/set?n=5")
        self.assertEqual(self.get("/set?n=9999", host="api.smiirl.com")[0], 404)
        self.assertEqual(json.loads(self.get("/api/state")[1])["number"], 5)

    def test_oversized_status_report_is_refused(self):
        req = urllib.request.Request(self.base + f"/v1.0/{MAC}/{KEY}/status", data=b"x" * 70000, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 413)

    def test_log_lines_cannot_be_forged(self):
        # A raw socket, because urllib won't send control characters.
        port = self.httpd.server_address[1]
        with socket.create_connection(("127.0.0.1", port), timeout=5) as c:
            c.sendall(b"GET /nothing\x1b[31m HTTP/1.1\r\nHost: x\x1b[0m\r\n\r\n")
            c.recv(4096)
        # The log line is written just after the reply goes out, so give it a moment.
        line = ""
        for _ in range(40):
            with open(os.path.join(self.tmp.name, "requests.log")) as f:
                found = [x for x in f.read().splitlines() if "/nothing" in x]
            if found:
                line = found[-1]
                break
            time.sleep(0.05)
        self.assertIn("-> 404", line)
        self.assertNotIn("\x1b", line)

    def test_unknown_paths_are_404_off_the_api_host(self):
        self.assertEqual(self.get("/nothing-here")[0], 404)


if __name__ == "__main__":
    unittest.main()
