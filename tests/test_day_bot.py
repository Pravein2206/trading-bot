import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bot, day_bot as d
H = 3600
T0 = 1_700_006_400 // 86400 * 86400

def series(c): return [(T0 + i * H, c[i - 1] if i else c[0], k) for i, k in enumerate(c)]
def getter(c, ok=True):
    def get(url):
        if not ok: raise OSError("down")
        if "kraken" in url: return {"error": [], "result": {"X": [[t, str(o), "0", "0", str(k), "0", "0", 1] for t, o, k in c], "last": 1}}
        return {"data": {"ohlc": [{"timestamp": str(t), "open": str(o), "close": str(k)} for t, o, k in c]}}
    return get

UP = [1000 * 1.001 ** i for i in range(240)]

class Tests(unittest.TestCase):
    def setUp(self): self.d = tempfile.TemporaryDirectory(); self.root = Path(self.d.name); self.sent = []
    def tearDown(self): self.d.cleanup()
    def go(self, c, n, **k): return d.run(self.root, c[n][0] + 600, getter(c[:n + 1], **k), 0, self.sent.append)

    def test_buys_at_5pm_sells_at_8am(self):
        c = series(UP); self.go(c, 48); s = self.go(c, 200)
        self.assertGreaterEqual(len(s["trades"]), 5)
        for t in s["trades"]:
            self.assertEqual((t["buy_time"] // H % 24, t["sell_time"] // H % 24, t["reason"]), (9, 0, "end of day"))
        self.assertAlmostEqual(s["cash"] + (s["buy"]["spent"] if s["buy"] else 0), 100 + sum(t["profit"] for t in s["trades"]), 6)

    def test_no_buy_when_falling(self):
        c = series([1000 * 0.999 ** i for i in range(240)]); self.go(c, 48); self.assertEqual(self.go(c, 200)["trades"], [])

    def test_stop_loss(self):
        p = UP[:60] + [UP[59] * 0.95] * 100; c = series(p); self.go(c, 48); s = self.go(c, 70)
        self.assertEqual(s["trades"][0]["reason"], "stop-loss")

    def test_catch_up_same_as_hourly_and_repeat_is_safe(self):
        c = series(UP)
        for n in range(48, 200): a = self.go(c, n)
        a = self.go(c, 199); (self.root / "day_state.json").unlink(); self.go(c, 48); b = self.go(c, 199)
        for k in ("cash", "qty", "trades", "equity", "fees", "drop"): self.assertEqual(a[k], b[k])

    def test_failure_keeps_account_and_never_touches_trend_account(self):
        c = series(UP); (self.root / "state.json").write_text("trend"); self.go(c, 48); x = (self.root / "day_state.json").read_bytes()
        with self.assertRaises(bot.BotError): self.go(c, 100, ok=False)
        self.assertEqual(x, (self.root / "day_state.json").read_bytes()); self.assertEqual((self.root / "state.json").read_text(), "trend")

if __name__ == "__main__": unittest.main()
