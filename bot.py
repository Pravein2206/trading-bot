"""Paper-trading bot. FAKE MONEY ONLY: it has no exchange login and cannot place an order.

  python bot.py                  catch up on every finished 4-hour candle, update the dashboard
  python bot.py --test-telegram  send one test message
  python bot.py --alert TEXT     send TEXT to Telegram (used when a cloud run fails)

Needs only Python 3.9+, no installs. Buys when the 20-candle average crosses above the
200-candle average; sells when it crosses back below or the price closes 3% under the buy price.
"""
import json, math, os, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

START, FAST, SLOW = 100.0, 20, 200
CAP, STOP, DAY_LIMIT, COST = 0.50, 0.03, 0.03, 0.002
STEP = 4 * 3600
MYT = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent


class BotError(Exception):
    """A problem that must stop the run without touching the saved account."""


# ---------- prices ----------
def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "paper-trading-bot"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def parse_kraken(d):
    if d.get("error"):
        raise BotError("Kraken said: %s" % d["error"])
    rows = next(v for k, v in d["result"].items() if k != "last")
    return [(int(r[0]), float(r[1]), float(r[4])) for r in rows]


def parse_bitstamp(d):
    return [(int(r["timestamp"]), float(r["open"]), float(r["close"])) for r in d["data"]["ohlc"]]


FEEDS = {
    "Kraken": ("https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=240", parse_kraken),
    "Bitstamp": ("https://www.bitstamp.net/api/v2/ohlc/btcusd/?step=14400&limit=1000", parse_bitstamp),
}


def check(candles, now, step=STEP, need=SLOW):
    """Reject bad data. Returns (finished candles, candle in progress or None)."""
    c = sorted(candles)
    if len(c) < need + 2:
        raise BotError("only %d candles" % len(c))
    for i, (t, o, k) in enumerate(c):
        if t % step or not (math.isfinite(o) and math.isfinite(k) and o > 0 and k > 0):
            raise BotError("bad candle at %d" % t)
        if i and t - c[i - 1][0] != step:
            raise BotError("missing or repeated candle at %d" % t)
        if i and not 0.5 < k / c[i - 1][2] < 2:
            raise BotError("impossible price jump at %d" % t)
    done = [x for x in c if x[0] + step <= now]
    live = [x for x in c if x[0] <= now < x[0] + step]
    if len(done) < need + 1 or now - (done[-1][0] + step) > 2 * step:
        raise BotError("prices are out of date")
    return done, (live[0] if live else None)


def fetch(now, get=get_json, pause=2, feeds=None, step=STEP, need=SLOW):
    good, bad = {}, []
    for name, (url, parse) in (feeds or FEEDS).items():
        for attempt in range(3):
            try:
                good[name] = check(parse(get(url)), now, step, need)
                break
            except Exception as e:
                why = "%s: %s" % (name, e if isinstance(e, BotError) else type(e).__name__)
                time.sleep(pause * attempt)
        else:
            bad.append(why)
    if not good:
        raise BotError("no usable prices (%s)" % "; ".join(bad))
    if len(good) == 2:
        a, b = ({t: k for t, _, k in g[0]} for g in good.values())
        t = max(set(a) & set(b))
        if abs(a[t] / b[t] - 1) > 0.02:
            raise BotError("Kraken and Bitstamp disagree by more than 2%")
    name = next(iter(good))
    return name, good[name], bad


# ---------- the account ----------
def new_state(done, live):
    first = live[1] if live else done[-1][2]
    return {"version": 1, "started": done[-1][0] + STEP, "last": done[-1][0], "cash": START, "qty": 0.0,
            "buy": None, "pending": None, "day": None, "day_start": START, "fees": 0.0,
            "hold_price": first, "trades": [], "equity": [], "summary_day": None}


def value(s, price):
    return s["cash"] + s["qty"] * price


def fill(s, t, price):
    """Carry out the order decided at the previous candle's close, at this candle's open."""
    p = s["pending"]
    s["pending"] = None
    if not p:
        return None
    if p["side"] == "buy":
        spend = min(s["cash"], CAP * value(s, price))
        fee = spend * COST
        s["qty"], s["cash"], s["fees"] = (spend - fee) / price, s["cash"] - spend, s["fees"] + fee
        s["buy"] = {"time": t, "price": price, "spent": spend}
        return {"side": "buy", "price": price, "rm": spend}
    gross = s["qty"] * price
    fee = gross * COST
    s["cash"], s["fees"], b = s["cash"] + gross - fee, s["fees"] + fee, s["buy"]
    s["qty"], s["buy"] = 0.0, None
    tr = {"buy_time": b["time"], "buy_price": b["price"], "sell_time": t, "sell_price": price,
          "spent": b["spent"], "profit": gross - fee - b["spent"], "reason": p["reason"]}
    s["trades"].append(tr)
    return {"side": "sell", "price": price, "rm": gross - fee, "profit": tr["profit"], "reason": p["reason"]}


def on_close(s, t, close, up, was_up):
    """Decide at a candle's close. The order is filled at the next candle's open."""
    now_value = value(s, close)
    day = datetime.fromtimestamp(t + STEP, MYT).strftime("%Y-%m-%d")
    if day != s["day"]:
        s["day_start"] = s["equity"][-1][1] if s["equity"] else START
        s["day"] = day
    s["equity"].append([t + STEP, now_value, START * (1 - COST) * close / s["hold_price"]])
    s["last"] = t
    if s["qty"]:
        if close <= s["buy"]["price"] * (1 - STOP):
            s["pending"] = {"side": "sell", "reason": "stop-loss"}
        elif not up:
            s["pending"] = {"side": "sell", "reason": "trend turned down"}
    elif up and not was_up and now_value > s["day_start"] * (1 - DAY_LIMIT):
        s["pending"] = {"side": "buy", "reason": "trend turned up"}


def averages(closes, i):
    return math.fsum(closes[i - FAST + 1:i + 1]) / FAST, math.fsum(closes[i - SLOW + 1:i + 1]) / SLOW


def advance(s, done, live):
    """Process every finished candle not seen yet, however long the bot was off."""
    times, closes, events = [c[0] for c in done], [c[2] for c in done], []
    if times[-1] < s["last"]:
        raise BotError("prices are older than the saved account")
    if s["last"] not in times or times.index(s["last"]) < SLOW - 1:
        raise BotError("the bot was off too long to catch up; see 'Starting again' in README.md")
    for i in range(times.index(s["last"]) + 1, len(done)):
        t, o, k = done[i]
        events.append(fill(s, t, o))
        (f, sl), (pf, ps) = averages(closes, i), averages(closes, i - 1)
        on_close(s, t, k, f > sl, pf > ps)
    if live and live[0] == s["last"] + STEP:
        events.append(fill(s, live[0], live[1]))
    return [e for e in events if e]


# ---------- output ----------
def write(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def dashboard(s, done, live, source, now):
    price = live[2] if live else done[-1][2]
    f, sl = averages([c[2] for c in done], len(done) - 1)
    d = {"updated": now, "source": source, "price": price, "balance": value(s, price),
         "hold": START * (1 - COST) * price / s["hold_price"], "fast": f, "slow": sl,
         "started": s["started"], "fees": s["fees"], "qty": s["qty"], "buy": s["buy"], "stop": STOP,
         "start": START, "trades": s["trades"], "equity": s["equity"]}
    return "window.BOT = " + json.dumps(d) + ";\n"


def describe(e):
    if e["side"] == "buy":
        return "Trend bot, fake BUY: RM%.2f of Bitcoin at $%s" % (e["rm"], format(e["price"], ",.0f"))
    return "Trend bot, fake SELL at $%s (%s): %s RM%.2f" % (format(e["price"], ",.0f"), e["reason"],
                                                 "profit" if e["profit"] >= 0 else "loss", abs(e["profit"]))


def summary(s, price):
    v, h = value(s, price), START * (1 - COST) * price / s["hold_price"]
    return "Trend bot (fake money)\nBalance: RM%.2f (%+.1f%%)\nJust holding: RM%.2f (%+.1f%%)\nNow: %s\nFinished trades: %d" % (
        v, 100 * (v / START - 1), h, 100 * (h / START - 1), "holding Bitcoin" if s["qty"] else "in cash, waiting", len(s["trades"]))


def telegram(text):
    token, chat = (os.environ.get(k, "").strip() for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"))
    if not token or not chat:
        return False
    try:
        body = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
        with urllib.request.urlopen("https://api.telegram.org/bot%s/sendMessage" % token, body, timeout=20):
            return True
    except Exception as e:           # never print the address: it contains the token
        print("Telegram message failed (%s %s)" % (type(e).__name__, getattr(e, "code", "")))
        return False


def run(root=ROOT, now=None, get=get_json, pause=2, send=telegram):
    now = int(now or time.time())
    path = root / "state.json"
    source, (done, live), problems = fetch(now, get, pause)
    if path.exists():
        try:
            s = json.loads(path.read_text(encoding="utf-8"))
            assert s["version"] == 1
        except Exception:
            raise BotError("state.json is damaged; restore an earlier copy from GitHub history")
        events = advance(s, done, live)
    else:
        s, events = new_state(done, live), []
    price = live[2] if live else done[-1][2]
    local = datetime.fromtimestamp(now, MYT)
    today = local.strftime("%Y-%m-%d")
    daily = local.hour >= 8 and s["summary_day"] != today
    if daily:
        s["summary_day"] = today
    write(path, json.dumps(s, indent=1))
    (root / "docs").mkdir(exist_ok=True)
    write(root / "docs" / "data.js", dashboard(s, done, live, source, now))
    for e in events:
        send(describe(e))
    if daily:
        send(summary(s, price))
    for p in problems:
        print("Note: one price source was unavailable,", p)
    for e in events:
        print(describe(e))
    print(summary(s, price))
    return s


if __name__ == "__main__":
    if "--test-telegram" in sys.argv:
        sys.exit(0 if telegram("Paper bot: Telegram works.") else "Not sent. Check both Telegram settings.")
    if "--alert" in sys.argv:
        telegram(" ".join(sys.argv[sys.argv.index("--alert") + 1:]) or "Paper bot: a run failed.")
        sys.exit(0)
    try:
        run()
    except BotError as e:
        sys.exit("STOPPED, account unchanged: %s" % e)
