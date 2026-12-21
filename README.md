# Smiirl custom counter

Show any number on a Smiirl flip counter, with a small self-hosted server that stands in for the Smiirl API.

A Smiirl counter is a split-flap display that shows one number from Smiirl's cloud. It's usually sold as an Instagram follower counter. I wanted mine to show the numbers my team works from each day. Smiirl sells a separate Custom model for your own numbers, and the settings on my model have no way to switch over.

So this is a server that answers the counter's requests in Smiirl's place. The counter shows whatever number I send it, and nothing on the counter itself is changed. It isn't a Smiirl product.

You don't need the hardware to try it. The repo includes a pretend counter that runs in a terminal.

![Terminal output of the demo: a curl request sets 1234, and the pretend counter draws five flaps reading blank, 1, 2, 3, 4](docs/img/simulator.png)

## Try the Smiirl counter simulator in two minutes

You need Python 3. There is nothing to install.

Start the server:

```bash
python3 server.py
```

In a second terminal, start the pretend counter:

```bash
python3 simulate_counter.py
```

In a third, send a number:

```bash
curl 'http://localhost:8077/set?n=1234'
```

The pretend counter makes the same requests as the firmware and draws the five flaps. It starts on 0. Your number follows within 10 seconds, because the server keeps different values that far apart so real drums can finish turning.

```text
Connected to http://localhost:8077. Polling /0123456789ab/number

14:15:24
┌───┐ ┌───┐ ┌───┐ ┌───┐ ┌───┐
│   │ │   │ │   │ │   │ │ 0 │
└───┘ └───┘ └───┘ └───┘ └───┘
14:15:34
┌───┐ ┌───┐ ┌───┐ ┌───┐ ┌───┐
│   │ │ 1 │ │ 2 │ │ 3 │ │ 4 │
└───┘ └───┘ └───┘ └───┘ └───┘
```

Each drum also has a blank flap and a striped flap, so you can split the display into two numbers:

```bash
curl 'http://localhost:8077/set?cells=24b00'
```

```text
14:15:44
┌───┐ ┌───┐ ┌───┐ ┌───┐ ┌───┐
│ 2 │ │ 4 │ │ ≡ │ │ 0 │ │ 0 │
└───┘ └───┘ └───┘ └───┘ └───┘
```

There is also a small page at `http://localhost:8077/` with the current value and a box to change it.

## How the Smiirl API works

![The counter asks your network for api.smiirl.com, your network points it to server.py, and you set the number with one request](docs/img/flow.svg)

The counter polls `api.smiirl.com` over plain HTTP. If your network answers that name with the address of your own machine, the counter's requests arrive at `server.py`.

The server has four requests to get right:

| The counter asks | The server answers |
|---|---|
| `GET /number` | The internet check. It must be exactly `{"number":1}`, sent straight away. |
| `GET /v1.0/<id>/<key>` | Where to poll for the display value, and how often. |
| `POST /v1.0/<id>/<key>/status` | An acknowledgement. |
| `GET /<id>/number` | The number to show. The server keeps this request open for up to 12 seconds and answers when the number changes. |

The first and third are rare. My counter sends them at boot and after a reconnect. The full notes are in [docs/protocol.md](docs/protocol.md), and [samples/counter-requests.txt](samples/counter-requests.txt) has two minutes of my counter's requests.

## Use it with a real Smiirl counter

Two things change from the demo. The server has to listen on port 80, and your router or local DNS has to point `api.smiirl.com` at it. [docs/setup-real-counter.md](docs/setup-real-counter.md) walks through both, plus how to check it, how to undo it and how to calibrate the drums.

Only do this with a counter you own, on a network you run. Smiirl doesn't support it, and while the counter is pointed at your server it can't fetch firmware updates from them.

The server is built for a home or office network. Out of the box it listens on your own machine only. Once you open it up for a counter, anyone on that network can change the number unless you set `SMIIRL_TOKEN`. Keep it off the public internet.

## Show a number that updates itself

`examples/feed.py` runs any command on a timer and puts the number it prints on the counter. If the command fails or prints anything other than one whole number, the counter keeps its last value.

```bash
python3 examples/feed.py --every 300 -- sh -c 'wc -l < orders.csv'
```

The same pattern works for open tickets or days to a launch. The file has two more examples at the top.

## What's in the repo

- `server.py` is the stand-in for the Smiirl API. One file, standard library only.
- `simulate_counter.py` is the pretend counter for the terminal.
- `examples/feed.py` keeps the counter showing a command's output.
- `tests/` covers the server's replies, the token, the timing between values and the pretend counter talking to the server end to end.
- `NOTES.txt` is the log of what was found over the two days it took, dead ends included.
- `samples/counter-requests.txt` is two minutes of what my counter asks for, from the server's log.
- `docs/` has the [protocol](docs/protocol.md) and the [setup guide for a real counter](docs/setup-real-counter.md).

Settings are environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `SMIIRL_PORT` | `8077` | Port the server listens on |
| `SMIIRL_BIND` | `127.0.0.1` | Address to listen on. A real counter needs `0.0.0.0`. |
| `SMIIRL_TOKEN` | none | If set, `/set` needs `&token=` to match |
| `SMIIRL_DATA_DIR` | the repo folder | Where the saved value and logs go |
| `SMIIRL_HOLD` | `12` | Seconds a display poll waits for a change |
| `SMIIRL_SETTLE` | `10` | Minimum seconds between two different values |
| `SMIIRL_TLS_WATCH` | off | Set to `1` to log HTTPS attempts on port 443, in case a firmware update starts using it |

## Three things that cost me the most time

The longer version, with the attempts that went nowhere, is in [NOTES.txt](NOTES.txt).

The counter went silent after my first version. I had kept `GET /number` open the way the display poll is kept open, but that request is the counter's internet check and it wants 12 exact bytes at once. Anything slower and it decides it's offline.

Then every digit was wrong by the same amount. Each change turns each drum one full revolution, and I had sent a second value while the drums were still turning, so they stopped out of step. The server now waits 10 seconds between different values, and the setup guide covers recalibrating.

Opening the counter's settings page also stopped it polling, and it stays stopped until it restarts. I leave those pages alone now, except to calibrate.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The tests start the server on a spare local port. They check the display encoding, the replies the firmware gets, the timing between values and the boot sequence from the pretend counter. GitHub runs them on every push to `main`, on Python 3.13 and the newest release. I also run them on 3.9, which is what the server was written on.

## How I built this

The goal and the decisions were mine. I built it with Claude Code, which ran the packet captures and wrote most of the Python and the tests to my direction. The protocol details were checked against Jon Pulsifer's working stand-in, credited below.

Published as a snapshot on December 21, 2026. My own setup and its history stay private.

## Credit

[jonpulsifer/infra](https://github.com/jonpulsifer/infra) runs a Smiirl counter from a homelab. Its `apps/smiirl` stand-in showed which replies the firmware depends on.

This project isn't affiliated with Smiirl or Instagram. Their names are their trademarks.

## Licence

MIT. See [LICENSE](LICENSE).
