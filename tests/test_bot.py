import json, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bot
S = bot.STEP
T0 = 1_700_000_000 // S * S

def series(closes, t0=T0):
    return [(t0 + i * S, closes[i - 1] if i else closes[0], c) for i, c in enumerate(closes)]

def kraken(c): return {"error": [], "result": {"XXBTZUSD": [[t, str(o), "0", "0", str(k), "0", "0", 1] for t, o, k in c], "last": c[-1][0]}}
def bitstamp(c): return {"data": {"pair": "BTC/USD", "ohlc": [{"timestamp": str(t), "open": str(o), "close": str(k), "high": "0", "low": "0", "volume": "0"} for t, o, k in c]}}

def getter(c, k=True, b=True, bmul=1):
    def get(url):
        if "kraken" in url:
            if not k: raise OSError("down")
            return kraken(c)
        if not b: raise OSError("down")
        return bitstamp([(t, o * bmul, x * bmul) for t, o, x in c])
    return get

# falls for a long time, then rises, then crashes
CL = [1000 - i for i in range(260)] + [741 + 6 * i for i in range(1, 90)] + [1275 * (0.985 ** i) for i in range(1, 60)]
ALL = series(CL)

class Tests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory(); self.root = Path(self.d.name); self.sent = []
    def tearDown(self): self.d.cleanup()
    def go(self, n, **kw):
        """Run as if candle n is in progress."""
        c = ALL[max(0, n - 700):n + 1]
        return bot.run(self.root, now=ALL[n][0] + 600, get=getter(c, **kw), pause=0, send=self.sent.append)

    def test_full_cycle_and_accounting(self):
        for n in range(230, len(ALL)): s = self.go(n)
        self.assertGreaterEqual(len(s["trades"]), 1)
        self.assertEqual(s["trades"][-1]["reason"][:4] in ("stop", "tren"), True)
        self.assertAlmostEqual(s["cash"], 100 + sum(t["profit"] for t in s["trades"]), 6)
        self.assertTrue(any("BUY" in m for m in self.sent) and any("SELL" in m for m in self.sent))

    def test_catching_up_gives_same_account_as_running_every_4_hours(self):
        for n in range(230, len(ALL)): a = self.go(n)
        (self.root / "state.json").unlink()
        self.go(230); b = self.go(len(ALL) - 1)
        for k in ("cash", "qty", "trades", "equity", "fees"): self.assertEqual(a[k], b[k])

    def test_running_twice_changes_nothing(self):
        self.go(230); a = self.go(300); b = self.go(300); self.assertEqual(a, b)

    def test_unfinished_candle_is_never_used_for_a_decision(self):
        self.go(230); a = self.go(290)
        (self.root / "state.json").unlink(); self.go(230)
        c = ALL[:290] + [(ALL[290][0], ALL[290][1], ALL[290][2] * 1.4)]
        b = bot.run(self.root, now=ALL[290][0] + 600, get=getter(c), pause=0, send=self.sent.append)
        self.assertEqual(a, b)

    def test_never_invests_more_than_half(self):
        for n in range(230, len(ALL)):
            s = self.go(n)
            if s["buy"]: self.assertLessEqual(s["buy"]["spent"], bot.CAP * 1.0001 * (s["cash"] + s["buy"]["spent"]))
            self.assertGreaterEqual(s["cash"], 0)

    def test_reads_real_kraken_rows(self):
        d = {"error": [], "result": {"XXBTZUSD": [
            [1798113600, "48271.2", "49858.2", "48114.8", "49337.7", "49113.1", "2408.76062430", 43132],
            [1798128000, "49337.5", "49918.9", "48268.1", "48350.7", "49234.8", "1524.13017750", 38153]], "last": 1798128000}}
        self.assertEqual(bot.parse_kraken(d), [(1798113600, 48271.2, 49337.7), (1798128000, 49337.5, 48350.7)])

    def test_one_source_down_still_works(self):
        self.go(230, k=False); self.go(231, b=False)

    def test_failures_leave_account_untouched(self):
        self.go(300); before = (self.root / "state.json").read_bytes()
        for kw in (dict(k=False, b=False), dict(bmul=1.05)):
            with self.assertRaises(bot.BotError): self.go(301, **kw)
        for c in (ALL[:200] + ALL[201:302], ALL[:301] + [(ALL[301][0], 1.0, 0.0)], ALL[:290], []):
            with self.assertRaises(bot.BotError):
                bot.run(self.root, now=ALL[301][0] + 600, get=getter(c), pause=0, send=self.sent.append)
        self.assertEqual(before, (self.root / "state.json").read_bytes())

    def test_damaged_account_file_is_not_overwritten(self):
        (self.root / "state.json").write_text("{oops")
        with self.assertRaises(bot.BotError): self.go(300)
        self.assertEqual((self.root / "state.json").read_text(), "{oops")

    def test_off_too_long(self):
        self.go(230)
        with self.assertRaises(bot.BotError):
            bot.run(self.root, now=ALL[-1][0] + 600, get=getter(ALL[150:]), pause=0, send=self.sent.append)

    def test_one_summary_per_day(self):
        for n in range(230, 230 + 18): self.go(n)
        import datetime as dt
        local = [dt.datetime.fromtimestamp(ALL[n][0] + 600, bot.MYT) for n in range(230, 230 + 18)]
        self.assertEqual(sum("Balance" in m for m in self.sent), len({x.date() for x in local if x.hour >= 8}))

    def test_daily_loss_limit_blocks_buying(self):
        s = bot.new_state(ALL[:230], None); s["day"] = "x"; s["cash"] = 96.0; s["equity"] = [[0, 100.0, 100.0]]
        bot.on_close(s, T0, 500.0, True, False); self.assertIsNone(s["pending"])
        s["cash"] = 98.0; s["day_start"] = 100.0; bot.on_close(s, T0, 500.0, True, False); self.assertEqual(s["pending"]["side"], "buy")

    def test_telegram_failure_hides_token(self):
        import io, contextlib, unittest.mock as m
        out = io.StringIO()
        with m.patch.dict(os.environ, TELEGRAM_BOT_TOKEN="SECRET123", TELEGRAM_CHAT_ID="1"), \
             m.patch("urllib.request.urlopen", side_effect=OSError("https://x/botSECRET123")), contextlib.redirect_stdout(out):
            self.assertFalse(bot.telegram("hi"))
        self.assertNotIn("SECRET123", out.getvalue())

if __name__ == "__main__": unittest.main()
