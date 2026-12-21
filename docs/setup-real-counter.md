# Running it with a real Smiirl counter

Try the [simulator](../README.md#try-the-smiirl-counter-simulator-in-two-minutes) first. Once that works, a real counter needs two more things: the server on port 80, and your network sending the counter's requests for `api.smiirl.com` to that server.

## Before you start

Do this only with a counter you own, on a network you run. Smiirl doesn't support any of this.

- While the counter is pointed at your server, it can't fetch firmware updates from Smiirl.
- Without `SMIIRL_TOKEN`, anyone on your network who can reach the server can change the number. Keep it off the public internet either way.
- `/set` is refused when it arrives under the `api.smiirl.com` name, so a web page can't change your number by linking to that address.

## 1. Run the server where the counter can reach it

The counter always connects to port 80, and the server has to listen on the network, not only on its own machine. Pick a machine that stays on, and give it a fixed address on your network.

The safer way is to leave the server on its normal port, as your normal user, and forward port 80 to it with the system firewall:

```bash
SMIIRL_BIND=0.0.0.0 SMIIRL_TOKEN=choose-something python3 server.py
```

Then forward port 80 to 8077. On Linux (on a Mac, use the direct way below):

```bash
sudo iptables -t nat -A PREROUTING -p tcp --dport 80 -j REDIRECT --to-port 8077
```

The quicker way is to run it on port 80 directly, which needs admin rights. The saved value and logs are then owned by the admin user, so give them a folder of their own with `SMIIRL_DATA_DIR`:

```bash
sudo mkdir -p /var/lib/smiirl
sudo SMIIRL_PORT=80 SMIIRL_BIND=0.0.0.0 SMIIRL_DATA_DIR=/var/lib/smiirl SMIIRL_TOKEN=choose-something python3 server.py
```

With `SMIIRL_TOKEN` set, changing the number needs the token: `/set?n=1234&token=choose-something`. The counter's own requests don't need it.

## 2. Point `api.smiirl.com` at the server

The counter looks up `api.smiirl.com` using the DNS server your router hands out. You need that lookup to return your server's address.

The counter ignored the DNS setting on its own settings page when I tested it, so make the change on the network side:

- **A router with local DNS records.** Add a record for `api.smiirl.com` that points to your server. Many routers call this "local DNS", "static DNS" or "host overrides".
- **A local DNS server** such as Pi-hole, AdGuard Home or dnsmasq. Add the same record there and have your router hand that DNS server out.

Either way, the record affects every device that uses that DNS server. Nothing else on a home network normally asks for `api.smiirl.com`, so in practice only the counter notices.

## 3. Check it

Restart the counter, then ask the server what it has seen:

```bash
curl http://<server-address>/api/state
```

`last_poll` shows the time of day of the counter's latest display poll. It should be within the last 15 seconds. If it says `never`, or an old time, the counter isn't reaching the server. Check the DNS record first.

Then set a number:

```bash
curl 'http://<server-address>/set?n=1234&token=choose-something'
```

The drums should turn within a few seconds.

## Going back

Remove the DNS record and restart the counter. It talks to Smiirl again and shows its normal number. Nothing on the counter itself was changed.

## Calibrating the drums

If every digit is off by the same amount, the drums are out of step with the firmware. This usually follows two values sent too close together.

1. Set all five drums to stripes: `curl 'http://<server-address>/set?cells=bbbbb&token=choose-something'`
2. Wait until `/api/state` shows `"last_sent": "bbbbb"`.
3. Open the counter's calibration page at `http://<counter-address>/calibrate/index.html` and follow it. You enter what each drum shows, then tap each drum until it shows stripes.
4. The counter restarts. Set your number again.

## Logs

The server writes two files in `SMIIRL_DATA_DIR`:

| File | What's in it |
|---|---|
| `requests.log` | Each change you make, and one line every 10 minutes for the counter's routine polls |
| `trace.log` | Every request from the counter, one short line each |

Each log starts again when it reaches about 1 MB and keeps one older copy.

`number.json` holds the current value, so a restart shows the same number.
