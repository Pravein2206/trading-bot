"""Paper-trading backtest: moving-average crossover, fake RM100, long only, no leverage.
Usage: python backtest.py PRICES_DIR
Decisions use only closed candles; fills happen at the NEXT candle's open."""
import sys, itertools
import numpy as np, pandas as pd

START, CAP, STOP, DAYLIM, COST = 100.0, 0.50, 0.03, 0.03, 0.002
SPLIT = pd.Timestamp("2025-12-26", tz="UTC")   # last year held back
BEGIN = pd.Timestamp("2018-01-01", tz="UTC")
END = pd.Timestamp("2026-12-25", tz="UTC")

def run(px, fast, slow, begin, end, cap=CAP, stop=STOP, daylim=DAYLIM, cost=COST):
    """px: {coin: DataFrame(open, close)} on one shared index (candle open time)."""
    coins = list(px); idx = px[coins[0]].index
    step = idx[1] - idx[0]
    o = {c: px[c].open.values for c in coins}; k = {c: px[c].close.values for c in coins}
    up = {}
    for c in coins:
        f, s = px[c].close.rolling(fast).mean(), px[c].close.rolling(slow).mean()
        up[c] = (f > s).values
    # "day" is the Malaysian day of the candle's close
    day = (idx + step).tz_convert("Asia/Kuala_Lumpur").strftime("%Y-%m-%d").values
    i0, i1 = idx.searchsorted(begin), idx.searchsorted(end)
    cash = START; q = dict.fromkeys(coins, 0.0); pos = {}; orders = []; trades = []; eq = []
    fees = 0.0; day_start = START; cur = None
    for i in range(max(i0, slow + 1), i1):
        for side, c, why in orders:
            p = o[c][i]
            if side == "sell":
                g = q[c] * p; fee = g * cost; cash += g - fee; fees += fee; b = pos.pop(c); q[c] = 0.0
                trades.append(dict(coin=c, buy_time=b[0], buy_price=b[1], sell_time=idx[i], sell_price=p,
                    spent_rm=b[2], profit_rm=g - fee - b[2], change_pct=100*((g - fee)/b[2]-1), sell_reason=why))
            else:
                total = cash + sum(q[x] * o[x][i] for x in coins)
                spend = min(cash, cap * total)
                if spend > 0.01:
                    fee = spend * cost; q[c] = (spend - fee) / p; cash -= spend; fees += fee
                    pos[c] = (idx[i], p, spend)
        orders = []
        e = cash + sum(q[c] * k[c][i] for c in coins)
        if day[i] != cur: day_start = eq[-1] if eq else START; cur = day[i]
        eq.append(e)
        blocked = e <= day_start * (1 - daylim)
        for c in coins:
            if q[c]:
                if stop and k[c][i] <= pos[c][1] * (1 - stop): orders.append(("sell", c, "stop-loss"))
                elif not up[c][i]: orders.append(("sell", c, "trend turned down"))
            elif up[c][i] and not up[c][i-1] and not blocked: orders.append(("buy", c, ""))
    eq = pd.Series(eq, idx[max(i0, slow + 1):i1])
    if len(eq):                       # value at the end as if everything were sold
        eq.iloc[-1] -= sum(q[c] * k[c][i1-1] for c in coins) * cost
    return eq, pd.DataFrame(trades), fees

def hold(px, begin, end, share=1.0):
    e = 0
    for c in px:
        d = px[c][(px[c].index >= begin) & (px[c].index < end)]
        part = START * share / len(px)
        e = e + part * (1 - COST) * d.close / d.open.iloc[0]
    e = e + START * (1 - share); e.iloc[-1] -= (e.iloc[-1] - START*(1-share)) * COST
    return e

def stats(eq, tr=None, fees=None):
    r = dict(final=eq.iloc[-1], ret=100*(eq.iloc[-1]/START-1),
             maxdd=100*(eq/np.maximum(eq.cummax(), START)-1).min())
    if tr is not None:
        r.update(trades=len(tr), win=100*(tr.profit_rm > 0).mean() if len(tr) else 0,
                 stops=(tr.sell_reason == "stop-loss").sum() if len(tr) else 0, fees=fees)
    return {a: round(float(b), 2) for a, b in r.items()}

def load(d):
    a = pd.read_csv(f"{d}/btc/data/historical/btcusd_bitstamp_1min_2012-2025.csv.gz")
    b = pd.read_csv(f"{d}/btc/data/updates/btcusd_bitstamp_1min_latest.csv")
    m = pd.concat([a, b]).drop_duplicates("timestamp").sort_values("timestamp")
    m = m[m.timestamp >= 1500000000]
    gaps = int((m.timestamp.diff().dropna() != 60).sum())
    m.index = pd.to_datetime(m.timestamp, unit="s", utc=True)
    h4 = m.resample("4h").agg({"open": "first", "close": "last"}).dropna()
    print("BTC minutes", len(m), "gaps", gaps, "4h candles", len(h4), h4.index[0], h4.index[-1])
    dd = {}
    for c in ("btc", "eth"):
        x = pd.read_csv(f"{d}/{c}_cm.csv", usecols=["time", "PriceUSD"]).dropna()
        x.index = pd.to_datetime(x.time, utc=True)
        dd[c.upper()] = pd.DataFrame({"open": x.PriceUSD.shift(1), "close": x.PriceUSD}).dropna()
    j = dd["BTC"].index.intersection(dd["ETH"].index)
    # cross-check the two sources
    z = (h4.close.resample("1D").last() / dd["BTC"].close - 1).loc["2018":].dropna()
    print("source disagreement: median abs %.3f%%  max %.2f%%" % (100*z.abs().median(), 100*z.abs().max()))
    return {"BTC": h4}, {c: dd[c].loc[j] for c in dd}

if __name__ == "__main__":
    btc, daily = load(sys.argv[1])
    grid = [(f, s) for f, s in itertools.product((6, 12, 20, 30, 50), (50, 100, 150, 200, 300)) if f*2 <= s]
    rows = []
    for f, s in grid:
        a = stats(*run(btc, f, s, BEGIN, SPLIT)); b = stats(*run(btc, f, s, SPLIT, END))
        rows.append(dict(fast=f, slow=s, score=a["ret"]/abs(a["maxdd"]), **{"train_"+k: v for k, v in a.items()}, **{"test_"+k: v for k, v in b.items()}))
    g = pd.DataFrame(rows).sort_values("score", ascending=False); g.to_csv("all_settings.csv", index=False)
    print(g.to_string(index=False))
    f, s = int(g.iloc[0].fast), int(g.iloc[0].slow); print("\nCHOSEN on 2018-2025 only:", f, s)
    for n, x, y in (("TRAIN", BEGIN, SPLIT), ("FINAL YEAR", SPLIT, END)):
        print(n); r = run(btc, f, s, x, y); print("  bot      ", stats(*r))
        print("  hold     ", stats(hold(btc, x, y))); print("  half hold", stats(hold(btc, x, y, .5)))
        print("  bot no cost", stats(*run(btc, f, s, x, y, cost=0))); print("  bot no stop", stats(*run(btc, f, s, x, y, stop=0)))
        r[1].to_csv(f"trades_{'final_year' if x == SPLIT else '2018_2025'}.csv", index=False)
    m = pd.DataFrame({"bot": run(btc, f, s, SPLIT, END)[0], "hold": hold(btc, SPLIT, END), "half": hold(btc, SPLIT, END, .5)})
    print(m.resample("14D").last().round(2).to_string())
    e = run(btc, f, s, BEGIN, SPLIT)[0]; h = hold(btc, BEGIN, SPLIT)
    print(pd.DataFrame({"bot": e, "hold": h}).resample("YE").last().round(1))
    # daily BTC+ETH: same length of averages in days, rounded
    df, ds = max(2, round(f/6)), round(s/6); dend = daily["BTC"].index[-1] + pd.Timedelta(days=1)
    print("\nDAILY BTC+ETH averages", df, ds, "to", dend)
    for n, x, y in (("to split", BEGIN, SPLIT), ("after split", SPLIT, dend)):
        print(n, "bot", stats(*run(daily, df, ds, x, y)), "hold", stats(hold(daily, x, y)))
    # look-ahead check: corrupting future prices must not change past results
    t = pd.Timestamp("2022-01-01", tz="UTC"); bad = btc["BTC"].copy(); bad.loc[bad.index >= t] *= 7
    p = run(btc, f, s, BEGIN, t)[0]; w = run({"BTC": bad}, f, s, BEGIN, SPLIT)[0]
    n = len(p) - 1; print("look-ahead check passed:", np.allclose(p.values[:n], w.values[:n]))
