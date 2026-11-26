"""Rebuild the bundled offline price fixtures from real Yahoo Finance history.

The live demos run with BACKTESTING_OFFLINE=1 on Render (yfinance is rate-limited
from cloud IPs), so these fixtures ARE the data visitors see. They must be:

  * real, split/dividend-adjusted daily prices (``auto_adjust=True``), and
  * long enough that the dashboard's walk-forward backtest (252-day lookback,
    21-day rebalance) has years of out-of-sample bars after the warm-up.

Writes two files from ONE download so both dashboard halves see the same history:

  packages/portfolio-optimization/portfolio_optimization_engine/data/sample_prices.csv
      wide: Date, <ticker close>...   (optimizer / efficient frontier)
  packages/backtesting/src/data/sample_ohlcv_universe.csv
      long: date, symbol, open, high, low, close, volume   (backtester)

Run from the repo root (needs network):

  .venv/bin/python scripts/build_sample_fixtures.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]

TICKERS = ["AAPL", "MSFT", "GOOGL", "AMZN", "JPM", "GS", "SPY"]
START = "2020-01-01"
END = "2025-01-01"  # yfinance end is exclusive -> last bar 2024-12-31

PRICES_OUT = (
    ROOT
    / "packages/portfolio-optimization/portfolio_optimization_engine/data/sample_prices.csv"
)
OHLCV_OUT = ROOT / "packages/backtesting/src/data/sample_ohlcv_universe.csv"


def main() -> None:
    raw = yf.download(
        TICKERS,
        start=START,
        end=END,
        auto_adjust=True,
        progress=False,
        group_by="ticker",
    )
    if raw is None or raw.empty:
        raise SystemExit("yfinance returned no data; check network / rate limits")

    frames = []
    for t in TICKERS:
        df = raw[t].dropna(how="all").copy()
        df.index = pd.to_datetime(df.index).tz_localize(None)
        df.index.name = "date"
        df.columns = [c.lower() for c in df.columns]
        df = df[["open", "high", "low", "close", "volume"]].dropna()
        df["symbol"] = t
        frames.append(df)

    long = pd.concat(frames).reset_index()[
        ["date", "symbol", "open", "high", "low", "close", "volume"]
    ]
    long[["open", "high", "low", "close"]] = long[
        ["open", "high", "low", "close"]
    ].round(4)
    long["volume"] = long["volume"].astype("int64")
    long = long.sort_values(["date", "symbol"])
    OHLCV_OUT.parent.mkdir(parents=True, exist_ok=True)
    long.to_csv(OHLCV_OUT, index=False, date_format="%Y-%m-%d")

    wide = long.pivot(index="date", columns="symbol", values="close")[TICKERS].dropna()
    wide.index.name = "Date"
    wide.to_csv(PRICES_OUT, date_format="%Y-%m-%d")

    print(f"wrote {OHLCV_OUT.relative_to(ROOT)}: {len(long)} rows")
    print(
        f"wrote {PRICES_OUT.relative_to(ROOT)}: {len(wide)} rows "
        f"{wide.index.min().date()} -> {wide.index.max().date()}"
    )


if __name__ == "__main__":
    main()
