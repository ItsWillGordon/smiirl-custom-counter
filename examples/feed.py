#!/usr/bin/env python3
# William Gordon, 2026. MIT licence, see LICENSE.
"""Keep the counter showing the output of any command.

Runs a command on a timer and sends the number it prints to server.py. The command's last
line of output has to be one whole number from 0 to 99999, such as 42 or 1,482. Anything
else (a failed command, text, a negative, a decimal, a number too big for five drums) and
the counter keeps its last value, because a wrong number on the wall is worse than a stale one.
If the server has a token, set SMIIRL_TOKEN here too.

Examples:
  # open pull requests in a repo you have cloned
  python3 examples/feed.py --every 300 -- sh -c 'gh pr list --json number --jq length'

  # days until a date
  python3 examples/feed.py --every 3600 -- python3 -c \\
      'from datetime import date; print((date(2027, 6, 1) - date.today()).days)'

  # lines in a file
  python3 examples/feed.py --every 60 -- sh -c 'wc -l < orders.csv'

Standard library only, Python 3.9+.
"""
import argparse
import os
import re
import subprocess
import sys
import time
import urllib.request


def parse_number(text):
    """The whole number on the last line of some output, or None if that line isn't one."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not re.fullmatch(r"\d{1,3}(,\d{3})*|\d+", lines[-1]):
        return None
    number = int(lines[-1].replace(",", ""))
    return number if number <= 99999 else None


def read_number(command, timeout=30):
    try:
        out = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return parse_number(out.stdout) if out.returncode == 0 else None


def send(server, number, token=""):
    url = f"{server.rstrip('/')}/set?n={number}" + (f"&token={token}" if token else "")
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.status == 200


def main(argv=None):
    ap = argparse.ArgumentParser(description="Show a command's output on the counter.")
    ap.add_argument("--server", default="http://localhost:8077", help="where server.py is listening")
    ap.add_argument("--every", type=float, default=60, help="seconds between runs (default 60)")
    ap.add_argument("--once", action="store_true", help="run once and exit")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="the command, after --")
    args = ap.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        ap.error("give a command after --")

    last = None
    while True:
        number = read_number(command)
        if number is None:
            print("the command didn't print a number from 0 to 99999; counter left as it is", file=sys.stderr)
        elif number != last:
            try:
                send(args.server, number, os.environ.get("SMIIRL_TOKEN", ""))
                print(f"{time.strftime('%H:%M:%S')} set {number}", flush=True)
                last = number
            except OSError as e:
                print(f"could not reach the server: {e}", file=sys.stderr)
        if args.once:
            return
        time.sleep(args.every)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
