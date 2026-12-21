# The Smiirl counter API, as the firmware uses it

These notes cover a Smiirl counter running ESP32 firmware `smiirl_2.0.7-1`. They come from packet captures of my own counter and from [jonpulsifer/infra](https://github.com/jonpulsifer/infra), which runs a working stand-in. Other models and firmware versions may differ.

The counter speaks plain HTTP to `api.smiirl.com` on port 80. It sends `Host: api.smiirl.com` and `User-Agent: ESP32 HTTP Client/1.0`.

## The four requests

| # | Request | Reply | Notes |
|---|---|---|---|
| 1 | `GET /number` | `{"number":1}` | The internet check, at boot and after a reconnect. The reply must be these 12 bytes, sent straight away. |
| 2 | `GET /v1.0/<id>/<key>` | bootstrap document | Sent at boot and about once a minute. |
| 3 | `POST /v1.0/<id>/<key>/status` | bootstrap document plus `"status":true` | A status report from the counter, at boot and after a reconnect. |
| 4 | `GET /<id>/number` | `{"number":1234}` | The display value. A long poll. |

`<id>` is the counter's hardware address as 12 hex digits. `<key>` is a token the counter was given at setup. The firmware sends the key on every bootstrap, and nothing in the reply depends on it.

### The bootstrap document

```json
{"result":true,"v":"smiirl_2.0.7-1","attribute":"number","url":"http://api.smiirl.com/<id>/number","interval":20,"code":200}
```

`url` is where the counter polls for the display value. `attribute` names the JSON field to read from that reply. `interval` is sent as Smiirl sends it. My counter polls again about two seconds after each reply, whatever the value.

The server also answers `GET /v1.0/register/<id>` with `{"result":true}` and `GET /` on the API hostname with `{"smiirl":"api"}`, following the stand-in in jonpulsifer/infra. I haven't seen my counter ask for either.

### The display poll

Smiirl's server holds this request open and answers when the number changes, or after about 17 seconds. `server.py` does the same with a 12 second hold, so a new value reaches the drums within a moment of being set.

## What goes in `number`

Each of the five drums has 12 flaps:

| Flap | Shows |
|---|---|
| `0` to `9` | the digit |
| `a` | blank |
| `b` | stripes |

- An integer, such as `302`, is right-aligned. The counter fills the leading drums with blanks.
- A five-character string, such as `"24b00"`, sets each drum on its own. Use it when you want a blank or stripes after the first digit, for example to split the display into two numbers.

## Timing

Every change turns each drum one full revolution. If a second value arrives while the drums are still turning, they stop out of step and every digit reads wrong by the same amount. `server.py` waits 10 seconds (`SMIIRL_SETTLE`) between two different values for that reason.

## Things that make the counter go quiet

- **A slow or different reply to `GET /number`.** The counter decides it has no internet and stops polling.
- **Opening the counter's own web pages.** It stops polling until it restarts. Calibration is the one reason to do it (see [setup](setup-real-counter.md#calibrating-the-drums)).
- **HTTPS.** This firmware doesn't use it. `server.py` can log HTTPS attempts on port 443 (`SMIIRL_TLS_WATCH=1`) so you'd know if a firmware update changed that.

## Where the stand-in differs from Smiirl's server

- It accepts any `<id>` and `<key>`.
- It answers every other path on the `api.smiirl.com` host with `{"api":"front"}`, as Smiirl's server does.
- It adds three routes of its own, which a counter never calls: `/set`, `/api/state` and a small web page at `/`. `/set` is refused under the `api.smiirl.com` name.
