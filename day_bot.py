"""Day-trading bot, for comparison with bot.py. FAKE MONEY ONLY, with its own RM100.

Once a day at 5pm Malaysian time it checks whether Bitcoin is higher than 6 hours earlier.
If so it buys with half the balance. It sells at 8am the next morning, or sooner if an hourly
candle closes 2% or more under the buy price. Same 0.2% cost per trade as the trend bot.
"""
import json, sys, time
from datetime import datetime
import bot
from bot import BotError

STEP, LOOKBACK, STOP = 3600, 6, 0.02
BUY_HOUR, LAST_HOUR = 8, 23      # UTC candles that close at 5pm and 8am Malaysian time
FEEDS = {"Kraken": ("https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=60", bot.parse_kraken),
         "Bitstamp": ("https://www.bitstamp.net/api/v2/ohlc/btcusd/?step=3600&limit=1000", bot.parse_bitstamp)}


def new_state(done):
    return {"version": 1, "started": done[-1][0] + STEP, "last": done[-1][0], "cash": bot.START, "qty": 0.0,
            "buy": None, "pending": None, "fees": 0.0, "trades": [], "equity": [], "peak": bot.START,
            "drop": 0.0, "summary_day": None}


def on_close(s, t, close, earlier):
    hour, v = t // 3600 % 24, bot.value(s, close)
    s["last"], s["peak"] = t, max(s["peak"], v)
    s["drop"] = min(s["drop"], 100 * (v / s["peak"] - 1))
    if (t + STEP) % bot.STEP == 0:
        s["equity"].append([t + STEP, round(v, 4)])
    if s["qty"]:
        if hour == LAST_HOUR:
            s["pending"] = {"side": "sell", "reason": "end of day"}
        elif close <= s["buy"]["price"] * (1 - STOP):
            s["pending"] = {"side": "sell", "reason": "stop-loss"}
    elif hour == BUY_HOUR and close > earlier:
        s["pending"] = {"side": "buy", "reason": "price rising"}


def advance(s, done, live):
    times, events = [c[0] for c in done], []
    if times[-1] < s["last"]:
        raise BotError("prices are older than the saved account")
    if s["last"] not in times or times.index(s["last"]) < LOOKBACK:
        raise BotError("the day bot was off too long to catch up; see 'Starting again' in README.md")
    for i in range(times.index(s["last"]) + 1, len(done)):
        t, o, k = done[i]
        events.append(bot.fill(s, t, o))
        on_close(s, t, k, done[i - LOOKBACK][2])
    if live and live[0] == s["last"] + STEP:
        events.append(bot.fill(s, live[0], live[1]))
    return [e for e in events if e]


def summary(s, price):
    v = bot.value(s, price)
    return "Day bot (fake money)\nBalance: RM%.2f (%+.1f%%)\nFinished trades: %d\nFees so far: RM%.2f" % (
        v, 100 * (v / bot.START - 1), len(s["trades"]), s["fees"])


def run(root=bot.ROOT, now=None, get=bot.get_json, pause=2, send=bot.telegram):
    now, path = int(now or time.time()), root / "day_state.json"
    source, (done, live), _ = bot.fetch(now, get, pause, FEEDS, STEP, 24)
    if path.exists():
        try:
            s = json.loads(path.read_text(encoding="utf-8"))
            assert s["version"] == 1
        except Exception:
            raise BotError("day_state.json is damaged; restore an earlier copy from GitHub history")
        events = advance(s, done, live)
    else:
        s, events = new_state(done), []
    price = live[2] if live else done[-1][2]
    local = datetime.fromtimestamp(now, bot.MYT)
    daily = local.hour >= 8 and s["summary_day"] != local.strftime("%Y-%m-%d")
    if daily:
        s["summary_day"] = local.strftime("%Y-%m-%d")
    bot.write(path, json.dumps(s, indent=1))
    (root / "docs").mkdir(exist_ok=True)
    d = {k: s[k] for k in ("started", "fees", "buy", "trades", "equity", "drop")}
    d.update(updated=now, price=price, balance=bot.value(s, price), stop=STOP)
    bot.write(root / "docs" / "day.js", "window.DAY = " + json.dumps(d) + ";\n")
    lines = [bot.describe(e).replace("Trend bot", "Day bot") for e in events]
    if lines:
        send("\n".join(lines))
    if daily:
        send(summary(s, price))
    print("\n".join(lines + [summary(s, price)]))
    return s


if __name__ == "__main__":
    try:
        run()
    except BotError as e:
        sys.exit("DAY BOT STOPPED, account unchanged: %s" % e)
