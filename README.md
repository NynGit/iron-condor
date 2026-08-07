# EMA Iron Condor — SPY

A Python backtest engine for an **EMA-filtered Iron Condor** options strategy on the SPY index. It uses an EMA trend filter to deploy the Iron Condor only in ranging markets, where it works best.

## What it does

**Iron Condor** — a neutral, defined-risk options trade with four legs (same expiry):

- **Short put** (lower strike) + **long put** below it → downside wing
- **Short call** (upper strike) + **long call** above it → upside wing
- Net credit received at entry
- Max profit = net credit; max loss = wing width − net credit (each side)

**EMA regime filter** — Iron Condors profit in *ranging* markets and lose in strong moves, so the EMA decides when to trade:

- **EMA(9) ≈ EMA(21)** (close together) → market is ranging → deploy the Iron Condor
- **EMA(9) far from EMA(21)** (strong trend) → skip and stay in cash

## Strategy parameters (defaults)

| Parameter | Value | Meaning |
|---|---|---|
| Fast EMA | 9 | Short trend line |
| Slow EMA | 21 | Long trend line |
| Regime band | 0.6% | EMA gap below this = ranging |
| Short delta | 0.16 | ~16-delta for each short leg |
| Wing width | $5 | Width of each spread (risk cap) |
| Days to expiry | 7 | Weekly contracts |
| IV | 20% | Assumed implied volatility |
| Initial capital | $100,000 | Starting equity |
| Risk per trade | 25% | Fraction of equity at risk |
| Commission | $0.65 / contract | Per option |

## How to run

Requires **Python 3** (no extra packages needed).

### Option 1 — Test with sample data
```bash
python3 iron_condor.py
```

### Option 2 — Test with real SPY data
```bash
python3 iron_condor.py your_spy.csv
```

**CSV format** (header row required):

```csv
date,open,high,low,close
2024-01-02,478.50,481.20,476.80,480.10
2024-01-03,480.10,482.50,477.30,481.90
```

Extra columns (e.g. `volume`) are ignored.

## Output / report

For every run the script prints:
- Initial capital & final equity
- Net P&L and total return (%)
- Number of trades
- Win rate
- Gross profit / gross loss
- Maximum drawdown
- Average win vs average loss
- The last 6 trades (strikes, contracts, credit, P&L)

## Configuring the strategy

All settings live in the `PARAMS` dictionary at the top of `iron_condor.py`:

```python
PARAMS = {
    "fast_ema": 9,
    "slow_ema": 21,
    "regime_band": 0.006,
    "short_delta": 0.16,
    "wing_width": 5.0,
    "days_to_expiry": 7,
    "iv": 0.20,
    "initial_capital": 100_000,
    "risk_frac": 0.25,
}
```

Widen `wing_width` for more credit (and more risk); tighten `regime_band` to only trade in calmer ranges.

## Important note

- This is a **backtest/learning tool**, not financial advice.
- Backtest results do **not** guarantee future performance.
- Adjust fees, width and sizing to match your broker before live use.

## Disclaimer

Trading options and futures involves substantial risk. Use this code for research and education only, and consult a qualified financial advisor before making real trades.
