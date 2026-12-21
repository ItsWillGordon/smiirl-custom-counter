#!/usr/bin/env python3
# William Gordon, 2026. MIT licence, see LICENSE.
"""A pretend Smiirl counter for the terminal, so you can try server.py without the hardware.

It makes the same requests, in the same order, as the real firmware:
  1. GET /number                the internet check, which must answer {"number":1}
  2. GET /v1.0/<id>/<key>       the bootstrap, which says where to poll and how often
  3. POST /v1.0/<id>/<key>/status
  4. GET <poll url>             over and over; each answer is drawn as five flaps

Usage:
  python3 server.py                     # in one terminal
  python3 simulate_counter.py           # in another
  curl 'http://localhost:8077/set?n=1234'

Standard library only, Python 3.9+.
"""
import argparse
import json
import sys
import time
import urllib.request
from urllib.parse import urlparse

DEVICE_ID = "0123456789ab"   # made up; a real counter sends its hardware address here
DEVICE_KEY = "0" * 12        # placeholder; the firmware sends a key and nothing checks it
DIGITS = 5
API_HOST = "api.smiirl.com"


def cells_from_wire(value):
    """Turn the server's {"number": ...} value into the five flaps a counter would show.

    An int is right-aligned and padded with blanks ("a"). A string is already five cells.
    """
    if isinstance(value, int):
        digits = str(max(0, min(10 ** DIGITS - 1, value)))
        return "a" * (DIGITS - len(digits)) + digits
    cells = str(value).lower()
    if len(cells) != DIGITS or any(c not in "0123456789ab" for c in cells):
        raise ValueError(f"not a display value: {value!r}")
    return cells


def draw(cells):
    """Five flaps as three lines of text. Blank flaps are empty, striped flaps show bars."""
    face = {"a": " ", "b": "≡"}
    top = " ".join("┌───┐" for _ in cells)
    mid = " ".join(f"│ {face.get(c, c)} │" for c in cells)
    bot = " ".join("└───┘" for _ in cells)
    return "\n".join((top, mid, bot))


class Counter:
    """The firmware's side of the conversation."""

    def __init__(self, server, timeout=30):
        self.server = server.rstrip("/")
        self.timeout = timeout

    def _request(self, path_or_url, data=None):
        # The real counter always says Host: api.smiirl.com, whatever address it reaches.
        url = path_or_url if path_or_url.startswith("http") else self.server + path_or_url
        req = urllib.request.Request(url, data=data, headers={"Host": API_HOST})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read())

    def internet_check(self):
        return self._request("/number") == {"number": 1}

    def bootstrap(self):
        doc = self._request(f"/v1.0/{DEVICE_ID}/{DEVICE_KEY}")
        # The server answers with a URL on api.smiirl.com. A real counter reaches that name
        # through its network; here we keep the path and stay on the server we were given.
        self.poll_path = urlparse(doc["url"]).path
        return doc

    def report_status(self):
        return self._request(f"/v1.0/{DEVICE_ID}/{DEVICE_KEY}/status", data=b"{}")

    def poll(self):
        """One display poll. Blocks until the server answers (it holds the request open)."""
        return cells_from_wire(self._request(self.poll_path)["number"])


def main(argv=None):
    ap = argparse.ArgumentParser(description="A pretend Smiirl counter for the terminal.")
    ap.add_argument("--server", default="http://localhost:8077", help="where server.py is listening")
    ap.add_argument("--once", action="store_true", help="show the current value and exit")
    args = ap.parse_args(argv)

    counter = Counter(args.server)
    try:
        if not counter.internet_check():
            sys.exit("The internet check failed. A real counter would go into setup mode here.")
        counter.bootstrap()
        counter.report_status()
        print(f"Connected to {args.server}. Polling {counter.poll_path}\n")
        shown = None
        # The server spaces different values 10 seconds apart (SMIIRL_SETTLE) so real drums can
        # finish turning. Expect that pause here too.
        while True:
            cells = counter.poll()
            if cells != shown:
                print(time.strftime("%H:%M:%S"))
                print(draw(cells), flush=True)
                shown = cells
            if args.once:
                return
    except KeyboardInterrupt:
        pass
    except (ValueError, KeyError) as e:
        sys.exit(f"The server sent something a counter wouldn't understand: {e!r}")
    except OSError as e:
        sys.exit(f"Could not reach {args.server}: {e}\nStart the server first: python3 server.py")


if __name__ == "__main__":
    main()
