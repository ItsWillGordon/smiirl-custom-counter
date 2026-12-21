# William Gordon, 2026. MIT licence, see LICENSE.
"""Two different values are kept apart, so real drums can finish turning."""
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from test_server import load_server


class Settle(unittest.TestCase):
    def test_second_value_waits_for_the_drums(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = load_server(tmp)
            s.SETTLE = 0.5
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), s.H)
            httpd.daemon_threads = True
            base = f"http://127.0.0.1:{httpd.server_address[1]}"
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                def get(path):
                    with urllib.request.urlopen(base + path, timeout=5) as r:
                        return json.load(r)
                get("/set?n=1")
                self.assertEqual(get("/0123456789ab/number"), {"number": 1})
                get("/set?n=2")
                started = time.time()
                self.assertEqual(get("/0123456789ab/number"), {"number": 2})
                self.assertGreaterEqual(time.time() - started, 0.4)
            finally:
                httpd.shutdown()


if __name__ == "__main__":
    unittest.main()
