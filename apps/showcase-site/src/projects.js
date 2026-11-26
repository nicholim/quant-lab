// Single source of truth for the 5 quant projects.
//
// All five live in one monorepo (nicholim/quant-lab); `path` is each project's
// subdirectory, used to build a deep link into the repo tree. `liveDemo: false`
// = not a hosted web service (no demo button): the market-data pipeline is a
// background worker (no HTTP endpoint) and the order-book engine is a native
// library (its real depth snapshot is the masthead figure).
//
// Every figure in `metrics` / `latency` must trace to a measured source:
//   backtesting   test count + coverage: `pytest` in packages/backtesting
//   order book    benchmarks: cpp/order-book/README.md (Apple M2 Pro, Release)
//                 test count: cpp/order-book/tests/test_order_book.cpp

export const GITHUB_OWNER = "nicholim";
export const GITHUB_REPO = "quant-lab";
export const REPO_URL = `https://github.com/${GITHUB_OWNER}/${GITHUB_REPO}`;

export const projects = [
  {
    repo: "backtesting-framework",
    path: "packages/backtesting",
    title: "Backtesting Framework",
    tagline: "Event-driven backtester with a web dashboard and CLI",
    summary:
      "A multi-asset, event-driven engine that fills at the next bar's open, with built-in " +
      "analytics, execution-cost modelling, resting LIMIT/STOP + OCO orders, opt-in short selling, " +
      "and an interactive Dash dashboard. Dashboard and demo runs are persisted to DuckDB for SQL " +
      "comparison.",
    metrics: ["254 tests", "90% test coverage", "~4,980 events/sec"],
    stack: ["Python 3.10+", "Dash", "DuckDB", "pandas"],
    versus: {
      vs: "backtrader / vectorbt / backtesting.py / zipline",
      note:
        "Event-driven by default rather than vectorized-first (vectorbt), multi-instrument (vs " +
        "backtesting.py's single instrument), with first-class execution costs, " +
        "opt-in signed-FIFO short selling, and a turnkey optimize-then-backtest workflow.",
    },
    liveDemo: true,
    demoUrl: "https://backtest.nicholaslimarsha.com",
    demoNote: "Dash web service on Render (gunicorn).",
  },
  {
    repo: "market-data-pipeline",
    path: "packages/market-data",
    title: "Market Data Pipeline",
    tagline: "Async streaming ingestion daemon for live market data",
    summary:
      "An asyncio + websockets daemon that streams trades from Binance or Coinbase, normalises them " +
      "to typed records, caches in Redis, and persists ticks + 1m OHLCV to TimescaleDB or a local " +
      "DuckDB file. Resilient reconnect/backoff, bounded-buffer backpressure, and a replay feeder.",
    metrics: ["Async streaming", "Reconnect with backoff", "Replay feeder"],
    stack: ["Python 3.11", "asyncio", "websockets", "Redis", "TimescaleDB"],
    versus: {
      vs: "cryptofeed / ccxt / ArcticDB",
      note:
        "One self-hostable daemon that bundles exchange streaming, a Redis cache, Timescale or " +
        "DuckDB persistence, a tested reconnect/backoff path, and a replay feeder.",
    },
    liveDemo: false,
    demoStatus: "Background worker, no public web UI",
    demoNote:
      "Dockerised background worker, not currently deployed (Render's free plan has no workers). " +
      "Runs locally via `make run-market-data`, with a " +
      "Streamlit monitor via `make run-market-monitor`.",
  },
  {
    repo: "options-pricing-calculator",
    path: "packages/options-pricing",
    title: "Options Pricing Calculator",
    tagline: "Pricing library + interactive Streamlit app and CLI",
    summary:
      "Black-Scholes-Merton and binomial-tree (European + American) pricing with the five Greeks, " +
      "higher-order Greeks (vanna/volga/charm), a Black-76 futures pricer, a Newton-Raphson IV " +
      "solver, and a vectorized batch API that prices live option chains from free data. The " +
      "hosted demo runs on a bundled sample chain.",
    metrics: ["Five Greeks", "Implied-vol surface", "European and American"],
    stack: ["Python 3.10+", "NumPy/SciPy", "Streamlit", "Plotly"],
    versus: {
      vs: "QuantLib / py_vollib / mibian",
      note:
        "More than vanilla European BS (py_vollib/mibian are European-only): adds American binomial " +
        "trees, higher-order Greeks, a vectorized IV surface, and a data layer that prices real " +
        "chains and shows per-contract mispricing. QuantLib is the institutional reference " +
        "(exotics, Heston, Monte Carlo); vanilla prices here are tested against textbook (Hull) " +
        "reference values.",
    },
    liveDemo: true,
    demoUrl: "https://options.nicholaslimarsha.com",
    demoNote: "Streamlit web service on Render (also deployable to Streamlit Community Cloud).",
  },
  {
    repo: "order-book-simulator",
    path: "cpp/order-book",
    title: "Order Book Simulator",
    tagline: "C++17 price-time-priority matching engine with Python viz",
    summary:
      "A limit-order-book matching engine in C++17 (price-time priority, partial fills, market/limit " +
      "orders, IOC/FOK/post-only, cancel/modify) with pybind11 bindings so Python drives the live " +
      "engine in-process, plus a Python simulator and visualiser.",
    metrics: ["~7.79M orders/sec", "p50 84 ns, native C++", "53 GoogleTest cases"],
    latency: {
      columns: ["Throughput", "p50", "p90", "p99"],
      rows: [
        { label: "Native C++", values: ["~7.79M/s", "84 ns", "250 ns", "500 ns"] },
        { label: "Python binding", values: ["~186k/s", "4.8 µs", "10.6 µs", "18.1 µs"] },
      ],
      caption: "500,000 orders per run, best of 3, Apple M2 Pro, Release build",
    },
    stack: ["C++17", "CMake", "pybind11", "Python (viz)", "GoogleTest"],
    versus: {
      vs: "ABIDES / mbt-gym",
      note:
        "A real price-time-priority matching engine (like ABIDES) rather than a model-based stochastic " +
        "fill simulator (mbt-gym, which does not match orders). Native C++ core for throughput, " +
        "Python-drivable via pybind11.",
    },
    liveDemo: false,
    demoStatus: "Native library, no hosted demo",
    demoNote:
      "Not a hosted service: a native library and simulator. Its real depth snapshot is the " +
      "masthead figure. A browser-runnable WASM build is future work.",
  },
  {
    repo: "portfolio-optimization-engine",
    path: "packages/portfolio-optimization",
    title: "Portfolio Optimization Engine",
    tagline: "Modern Portfolio Theory optimizer (library + CLI + API)",
    summary:
      "Mean-variance / MPT optimization (max Sharpe, min volatility, risk parity, max Sortino, " +
      "min CVaR, target return/vol), a true solved efficient frontier, Hierarchical Risk Parity, " +
      "Black-Litterman views, and Ledoit-Wolf shrinkage, all on a numpy/scipy-only stack (no cvxpy).",
    metrics: ["Max Sharpe and HRP", "Solved frontier", "numpy/scipy only"],
    stack: ["Python 3.10+", "scipy", "pandas", "FastAPI"],
    versus: {
      vs: "PyPortfolioOpt / riskfolio-lib / skfolio / cvxpy",
      note:
        "A focused, well-tested MPT optimizer (HRP, Black-Litterman, Ledoit-Wolf, and a solved " +
        "frontier on a numpy/scipy-only stack, no cvxpy) reused by the backtester, plus a thin " +
        "FastAPI demo, rather than a broad convex-optimization toolkit.",
    },
    liveDemo: true,
    demoUrl: "https://portfolio-optimization-api-k31s.onrender.com/docs",
    demoNote: "FastAPI service on Render (uvicorn). Opens the interactive /docs (Swagger) UI.",
  },
];
