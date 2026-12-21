# William Gordon, 2026. MIT licence, see LICENSE.
"""With SMIIRL_TOKEN set, /set needs the token."""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from test_server import load_server


class Token(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["SMIIRL_TOKEN"] = "test-only"
        try:
            cls.s = load_server(cls.tmp.name)
        finally:
            del os.environ["SMIIRL_TOKEN"]
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), cls.s.H)
        cls.httpd.daemon_threads = True
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def code(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    def test_set_without_the_token_is_refused(self):
        self.assertEqual(self.code("/set?n=1"), 403)
        self.assertEqual(self.code("/set?n=1&token=wrong"), 403)

    def test_set_with_the_token_works_and_the_log_hides_it(self):
        self.assertEqual(self.code("/set?n=7&token=test-only"), 200)
        with urllib.request.urlopen(self.base + "/api/state", timeout=5) as r:
            self.assertEqual(json.load(r)["number"], 7)
        with open(os.path.join(self.tmp.name, "requests.log")) as f:
            self.assertNotIn("test-only", f.read())


if __name__ == "__main__":
    unittest.main()
