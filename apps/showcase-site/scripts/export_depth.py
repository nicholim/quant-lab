"""Export a real order-book depth snapshot for the showcase masthead.

Drives the C++ matching engine (pybind11 binding) through the repo's own
simulator with its default seed, then writes the resulting depth ladders to
src/depth-snapshot.json. The showcase draws the chart from this file, so the
figure is genuine engine output rather than an illustration.

Build the binding first (cpp/order-book: cmake -S . -B build && cmake --build build),
then run with the same Python the binding was built for:

  python3 apps/showcase-site/scripts/export_depth.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "cpp/order-book/python"))

import simulator  # resolvable only after the sys.path insert above

ORDERS = 2000
SEED = 42  # simulator.py's default seed
LEVELS = 20
OUT = Path(__file__).resolve().parents[1] / "src" / "depth-snapshot.json"


def main() -> None:
    r = simulator.simulate(ORDERS, seed=SEED, depth_levels=LEVELS)
    snapshot = {
        "symbol": r.symbol,
        "orders": r.n_orders,
        "seed": SEED,
        "trades": r.n_trades,
        "bestBid": r.best_bid,
        "bestAsk": r.best_ask,
        "bids": [[round(d["price"], 2), d["quantity"]] for d in r.bids],
        "asks": [[round(d["price"], 2), d["quantity"]] for d in r.asks],
    }
    OUT.write_text(json.dumps(snapshot, indent=2) + "\n")
    print(
        f"wrote {OUT.relative_to(ROOT)}: bid {r.best_bid} / ask {r.best_ask}, {r.n_trades} trades"
    )


if __name__ == "__main__":
    main()
