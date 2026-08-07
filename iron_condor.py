#!/usr/bin/env python3
"""
EMA-Filtered Iron Condor backtest for SPY.

python3 iron_condor.py                  # sample data
python3 iron_condor.py <spy.csv>       # date,open,high,low,close
"""

import sys
import csv
import math
from datetime import datetime, timedelta
from statistics import NormalDist

N = NormalDist().cdf

PARAMS = {
    "fast_ema": 9,
    "slow_ema": 21,
    "regime_band": 0.006,      # |ema_fast-ema_slow|/price below this = ranging
    "short_delta": 0.16,       # target delta for each short leg
    "wing_width": 5.0,         # width between short and long leg on each side
    "strike_step": 1.0,
    "days_to_expiry": 7,
    "iv": 0.20,
    "risk_free": 0.05,
    "initial_capital": 100_000,
    "risk_frac": 0.25,
    "per_contract": 100,
    "commission": 0.65,
}


def ema(values, period):
    if period <= 0:
        return values
    mult = 2.0 / (period + 1)
    out = [None] * len(values)
    if not values:
        return out
    out[0] = values[0]
    for i in range(1, len(values)):
        out[i] = (values[i] - out[i - 1]) * mult + out[i - 1]
    return out


def _d1(S, K, T, r, sigma):
    if sigma <= 0 or T <= 0:
        return 0.0
    return (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))


def bs_call(S, K, T, r, sigma):
    if T <= 0:
        return max(S - K, 0.0)
    d1 = _d1(S, K, T, r, sigma)
    d2 = d1 - sigma * math.sqrt(T)
    return S * N(d1) - K * math.exp(-r * T) * N(d2)


def bs_put(S, K, T, r, sigma):
    if T <= 0:
        return max(K - S, 0.0)
    d1 = _d1(S, K, T, r, sigma)
    d2 = d1 - sigma * math.sqrt(T)
    return K * math.exp(-r * T) * N(-d2) - S * N(-d1)


def put_delta(S, K, T, r, sigma):
    if T <= 0:
        return -1.0 if S < K else 0.0
    return N(_d1(S, K, T, r, sigma)) - 1.0


def call_delta(S, K, T, r, sigma):
    if T <= 0:
        return 1.0 if S > K else 0.0
    return N(_d1(S, K, T, r, sigma))


def find_short_put(S, T, r, sigma, target_delta, step):
    k = S
    best_k, best_err = None, 1e9
    while k > 0:
        d = put_delta(S, k, T, r, sigma)
        err = abs(d - (-target_delta))
        if err < best_err:
            best_err = err
            best_k = k
        if d < -target_delta and err > best_err and best_err < 0.05:
            break
        if k <= 0.5:
            break
        k -= step
    return round(best_k, 1)


def find_short_call(S, T, r, sigma, target_delta, step):
    k = S
    best_k, best_err = None, 1e9
    guard = 0
    while guard < 10000:
        d = call_delta(S, k, T, r, sigma)
        err = abs(d - target_delta)
        if err < best_err:
            best_err = err
            best_k = k
        if d < target_delta and err > best_err and best_err < 0.05:
            break
        k += step
        guard += 1
    return round(best_k, 1)


def load_csv(path):
    rows = []
    with open(path, "r") as f:
        for r in csv.DictReader(f):
            rows.append({"date": datetime.strptime(r["date"], "%Y-%m-%d"),
                         "close": float(r["close"])})
    return rows


def generate_sample_data(n=400, start=490, seed=11):
    import random
    random.seed(seed)
    rows = []
    price = start
    base = datetime(2024, 1, 2)
    for i in range(n):
        ret = 0.0002 + random.gauss(0, 0.007)
        price = max(price * (1 + ret), 1.0)
        rows.append({"date": base + timedelta(days=i), "close": round(price, 2)})
    return rows


def run_backtest(rows, p):
    initial = p["initial_capital"]
    realized = 0.0
    trades = []
    equity_curve = []
    peak = initial
    max_dd = 0.0

    closes = [r["close"] for r in rows]
    efast = ema(closes, p["fast_ema"])
    eslow = ema(closes, p["slow_ema"])

    def days_left(pos, today):
        return max((pos["expiry"] - today).days / 365.0, 0.0)

    def spread_value(close, pos, T):
        return (bs_call(close, pos["shortCall"], T, p["risk_free"], p["iv"])
                - bs_call(close, pos["longCall"], T, p["risk_free"], p["iv"])
                + bs_put(close, pos["shortPut"], T, p["risk_free"], p["iv"])
                - bs_put(close, pos["longPut"], T, p["risk_free"], p["iv"]))

    def enter(today, close):
        nonlocal realized
        T = p["days_to_expiry"] / 365.0
        shortPut = find_short_put(close, T, p["risk_free"], p["iv"],
                                  p["short_delta"], p["strike_step"])
        longPut = shortPut - p["wing_width"]
        shortCall = find_short_call(close, T, p["risk_free"], p["iv"],
                                    p["short_delta"], p["strike_step"])
        longCall = shortCall + p["wing_width"]
        credit = (bs_put(close, shortPut, T, p["risk_free"], p["iv"])
                  - bs_put(close, longPut, T, p["risk_free"], p["iv"])
                  + bs_call(close, shortCall, T, p["risk_free"], p["iv"])
                  - bs_call(close, longCall, T, p["risk_free"], p["iv"]))
        put_margin = max(p["wing_width"] - credit_side(p, close, T, shortPut, longPut, "put"), 1.0)
        call_margin = max(p["wing_width"] - credit_side(p, close, T, shortCall, longCall, "call"), 1.0)
        margin_per = max(put_margin, call_margin) * p["per_contract"]
        equity = initial + realized
        contracts = max(1, int((equity * p["risk_frac"]) / margin_per))
        contracts = min(contracts, max(1, int(equity / margin_per)))
        return {"entry_date": today,
                "expiry": today + timedelta(days=p["days_to_expiry"]),
                "shortPut": shortPut, "longPut": longPut,
                "shortCall": shortCall, "longCall": longCall,
                "credit": credit, "contracts": contracts,
                "fee": contracts * 4 * p["commission"]}

    def close_and_realize(pos, today, close, reason):
        nonlocal realized
        T = days_left(pos, today)
        if T <= 0:
            sv = (max(0.0, close - pos["shortCall"]) - max(0.0, close - pos["longCall"])
                  + max(0.0, pos["shortPut"] - close) - max(0.0, pos["longPut"] - close))
        else:
            sv = spread_value(close, pos, T)
        pnl = (pos["credit"] - sv) * pos["contracts"] * p["per_contract"] - pos["fee"]
        realized += pnl
        trades.append({"entry_date": pos["entry_date"], "exit_date": today,
                       "shortPut": pos["shortPut"], "shortCall": pos["shortCall"],
                       "contracts": pos["contracts"], "credit": round(pos["credit"], 2),
                       "pnl": round(pnl, 2), "exit_close": round(close, 2), "reason": reason})

    def credit_side(p, close, T, shortK, longK, side):
        if side == "put":
            return bs_put(close, shortK, T, p["risk_free"], p["iv"]) \
                   - bs_put(close, longK, T, p["risk_free"], p["iv"])
        return bs_call(close, shortK, T, p["risk_free"], p["iv"]) \
               - bs_call(close, longK, T, p["risk_free"], p["iv"])

    open_pos = None
    for i, r in enumerate(rows):
        close = r["close"]
        today = r["date"]
        f, s = efast[i], eslow[i]
        ranging = f is not None and s is not None \
                  and abs(f - s) / close < p["regime_band"]

        if open_pos is not None and not ranging:
            close_and_realize(open_pos, today, close, "trend_break")
            open_pos = None

        if open_pos is None and ranging:
            open_pos = enter(today, close)
        elif open_pos is not None and open_pos["expiry"] <= today:
            close_and_realize(open_pos, today, close, "expiry")
            open_pos = enter(today, close)

        if open_pos is not None:
            T = days_left(open_pos, today)
            sv = spread_value(close, open_pos, T)
            open_pnl = ((open_pos["credit"] - sv) * open_pos["contracts"]
                        * p["per_contract"] - open_pos["fee"])
        else:
            open_pnl = 0.0

        eq = initial + realized + open_pnl
        equity_curve.append(eq)
        if eq > peak:
            peak = eq
        if peak > 0:
            dd = (peak - eq) / peak
            if dd > max_dd:
                max_dd = dd

    if open_pos is not None:
        close_and_realize(open_pos, rows[-1]["date"], rows[-1]["close"], "end_of_data")

    return trades, equity_curve, max_dd


def avg(v, n):
    return round(v / n, 2) if n else 0.0


def report(trades, equity_curve, p, max_dd):
    if not trades:
        print("No trades generated.")
        return
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    net = sum(t["pnl"] for t in trades)
    final = equity_curve[-1] if equity_curve else p["initial_capital"]
    print("=" * 62)
    print(f"  EMA-FILTERED IRON CONDOR (SPY)  EMA({p['fast_ema']}/{p['slow_ema']})")
    print("=" * 62)
    print(f"  Initial Capital      : ${p['initial_capital']:,.0f}")
    print(f"  Final Equity         : ${final:,.0f}")
    print(f"  Net P&L              : ${net:,.0f}")
    print(f"  Return               : {net/p['initial_capital']*100:+.2f}%")
    print(f"  Trades (rolls)       : {len(trades)}")
    print(f"  Win Rate             : {len(wins)/len(trades)*100:.1f}%")
    print(f"  Gross Profit         : ${sum(t['pnl'] for t in wins):,.0f}")
    print(f"  Gross Loss           : ${sum(t['pnl'] for t in losses):,.0f}")
    print(f"  Max Drawdown         : {max_dd*100:.1f}%")
    print(f"  Avg Win / Avg Loss   : ${avg(sum(t['pnl'] for t in wins), len(wins))}"
          f" / ${avg(sum(t['pnl'] for t in losses), len(losses))}")
    print("-" * 72)
    print("  Last 6 trades:")
    print(f"  {'S-Put':>7}{'S-Call':>8}{'Cont':>6}{'Credit':>8}{'P&L':>12}")
    for t in trades[-6:]:
        print(f"  {t['shortPut']:>7.0f}{t['shortCall']:>8.0f}{t['contracts']:>6}"
              f"{t['credit']:>8.2f}{t['pnl']:>12.2f}")
    print("=" * 72)


def main():
    p = dict(PARAMS)
    if len(sys.argv) > 1:
        rows = load_csv(sys.argv[1])
        print(f"Loaded {len(rows)} rows from {sys.argv[1]}")
    else:
        rows = generate_sample_data()
        print("Using synthetic SPY sample data.")
    trades, curve, dd = run_backtest(rows, p)
    report(trades, curve, p, dd)


if __name__ == "__main__":
    main()
