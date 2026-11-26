"""Unified Plotly Dash dashboard: optimize a portfolio, then backtest it.

Pick tickers / dates / objective, click Run, and the app (1) optimizes the
portfolio with the optimization engine (efficient frontier, weights, Monte Carlo
VaR/CVaR) and (2) runs a walk-forward rebalancing backtest of that objective
through the backtesting framework (equity, drawdown, beta/alpha): the engine
feeding the backtester, end to end.

Run:  python dashboard.py   (then open http://127.0.0.1:8050)

The figure/metric builders below are pure functions of already-computed data, so
they are unit-tested without launching a server.
"""

import os

import plotly.graph_objects as go
import plotly.io as pio
from dash import Dash, Input, Output, State, dcc, html
from portfolio_optimization_engine.analysis import run_analysis
from portfolio_optimization_engine.config import AnalysisConfig

from src.analytics import PerformanceAnalytics
from src.backtest import Backtest
from src.data_handler import YFinanceDataHandler
from src.datastore import DataStore
from src.execution import SimulatedExecution
from src.market_data import MarketDataError, _offline_enabled
from src.portfolio import Portfolio
from src.strategy import OptimizationRebalanceStrategy

# --- Shared visual identity (kept in sync with assets/dashboard.css) ---
# Same brand DNA as the showcase site: near-black ink, paper, one signal-red
# accent. Semantic green/red carry P&L; the accent is reserved for the chosen
# objective and interactive state, never decoration.

INK = "#1d1f24"
INK_SOFT = "#565a63"
POS = "#1f9d63"
NEG = "#cf3a22"
ACCENT = "#cf3a22"
MUTED = "#9aa0a8"
GRID = "#e9ebee"
SANS = "Hanken Grotesk, -apple-system, Segoe UI, system-ui, sans-serif"


# Restrained sequential scale for the random-portfolio cloud (pale -> ink),
# replacing the rainbow Viridis so the chart reads on-brand.
_SHARPE_SCALE = [[0.0, "#d9dbde"], [0.5, "#9aa0a8"], [1.0, INK]]

# A single Plotly template so every figure shares fonts, gridlines, margins and
# legend placement. Registered under "quantlab" and applied per-figure.
_TEMPLATE = go.layout.Template(
    layout=go.Layout(
        font=dict(family=SANS, color=INK, size=13),
        # Title pinned to the top of the figure and the legend on its own line just
        # above the plot area, so a long legend can never run into the title.
        title=dict(
            font=dict(size=16, color=INK),
            x=0.01,
            xanchor="left",
            y=1,
            yanchor="top",
            yref="container",
            pad=dict(t=16),
        ),
        paper_bgcolor="white",
        plot_bgcolor="white",
        colorway=[INK, POS, ACCENT, "#6b7280", MUTED, "#3f4248"],
        xaxis=dict(
            gridcolor=GRID, zerolinecolor=GRID, linecolor=GRID, ticks="outside", automargin=True
        ),
        yaxis=dict(
            gridcolor=GRID, zerolinecolor=GRID, linecolor=GRID, ticks="outside", automargin=True
        ),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        margin=dict(l=72, r=24, t=88, b=52),
        hoverlabel=dict(font=dict(family=SANS, size=12)),
    )
)
pio.templates["quantlab"] = _TEMPLATE
_TPL = "quantlab"

# Tickers covered by the bundled offline fixture (src/data/sample_ohlcv_universe.csv,
# built by scripts/build_sample_fixtures.py). SPY is the benchmark.
OFFLINE_TICKERS = ["AAPL", "MSFT", "GOOGL", "AMZN", "JPM", "GS"]

# Display names, sentence case. Keyed by run_analysis result key.
RESULT_LABELS = {
    "max_sharpe": "Max Sharpe",
    "min_vol": "Min volatility",
    "risk_parity": "Risk parity",
    "sortino": "Max Sortino",
    "min_cvar": "Min CVaR",
    "min_cdar": "Min CDaR",
    "hrp": "HRP",
}

# Maps the dashboard dropdown value -> the key ``run_analysis`` uses in its
# ``results`` dict (see analysis._OBJECTIVE_METHODS). Every value here MUST be a
# valid run_analysis objective so ``analysis["results"][OBJECTIVE_TO_KEY[obj]]``
# always resolves; the dashboard calls run_analysis with objective="all", which
# computes all of these. ``hrp`` (Hierarchical Risk Parity) is solver-free and a
# valid run_analysis objective, so it slots in like the rest.
OBJECTIVE_TO_KEY = {
    "sharpe": "max_sharpe",
    "min_vol": "min_vol",
    "risk_parity": "risk_parity",
    "sortino": "sortino",
    "min_cvar": "min_cvar",
    "hrp": "hrp",
}

# Distinct symbol per objective; color is assigned at plot time (the chosen
# objective in accent red, the rest muted ink) so the legend reads calm.
_MARKER_SYMBOL = {
    "max_sharpe": "star",
    "min_vol": "circle",
    "risk_parity": "diamond",
    "sortino": "triangle-up",
    "min_cvar": "square",
    "hrp": "cross",
    "min_cdar": "hexagon",
}


# --- Figure builders (pure) ---


def frontier_figure(frontier, results, chosen=None) -> go.Figure:
    fig = go.Figure()
    # SVG Scatter, not Scattergl: WebGL traces render on a canvas above every SVG
    # trace, which hid the selected-objective marker behind the cloud. ~2k points
    # is well within SVG's comfortable range.
    fig.add_trace(
        go.Scatter(
            x=frontier["volatility"],
            y=frontier["return"],
            mode="markers",
            marker=dict(
                size=5,
                color=frontier["sharpe"],
                colorscale=_SHARPE_SCALE,
                colorbar=dict(title="Sharpe", outlinewidth=0, thickness=12),
                opacity=0.45,
            ),
            name="Random portfolios",
            hovertemplate="vol %{x:.1%}<br>ret %{y:.1%}<extra></extra>",
        )
    )
    # The other objectives collapse into ONE muted "Other objectives" legend
    # entry (not six rainbow rows), and the chosen objective is a single red
    # star on top, so the legend reads as three clean items.
    others = [(n, r) for n, r in results.items() if n != chosen]
    if others:
        fig.add_trace(
            go.Scatter(
                x=[r.volatility for _, r in others],
                y=[r.expected_return for _, r in others],
                mode="markers",
                marker=dict(
                    size=10,
                    symbol=[_MARKER_SYMBOL.get(n, "circle") for n, _ in others],
                    color=MUTED,
                    line=dict(width=1, color="white"),
                ),
                name="Other objectives",
                text=[RESULT_LABELS.get(n, n) for n, _ in others],
                hovertemplate="<b>%{text}</b><br>vol %{x:.1%}<br>ret %{y:.1%}<extra></extra>",
            )
        )
    if chosen in results:
        res = results[chosen]
        label = RESULT_LABELS.get(chosen, chosen)
        fig.add_trace(
            go.Scatter(
                x=[res.volatility],
                y=[res.expected_return],
                mode="markers",
                marker=dict(
                    size=18,
                    symbol=_MARKER_SYMBOL.get(chosen, "star"),
                    color=ACCENT,
                    line=dict(width=1.5, color="white"),
                ),
                name=f"{label} (selected)",
                hovertemplate=f"<b>{label}</b><br>vol %{{x:.1%}}<br>ret %{{y:.1%}}<extra></extra>",
            )
        )
    fig.update_layout(
        title="Efficient frontier",
        xaxis_title="Annualized volatility (σ)",
        yaxis_title="Annualized return",
        xaxis_tickformat=".0%",
        yaxis_tickformat=".0%",
        height=600,
        template=_TPL,
    )
    return fig


def weights_figure(result, tickers) -> go.Figure:
    pairs = [(t, w) for t, w in zip(tickers, result.weights, strict=False) if abs(w) > 0.005]
    fig = go.Figure(
        go.Bar(
            x=[t for t, _ in pairs],
            y=[w for _, w in pairs],
            marker_color=INK,
            hovertemplate="%{x}: %{y:.1%}<extra></extra>",
        )
    )
    fig.update_layout(
        title="Optimal weights",
        margin=dict(t=56),  # single series: no legend row to make room for
        xaxis_title="Asset",
        yaxis_title="Portfolio weight",
        yaxis_tickformat=".0%",
        height=360,
        template=_TPL,
    )
    return fig


def equity_figure(analytics, oos_start=None) -> go.Figure:
    """Strategy equity, plus buy-and-hold SPY rebased to the same capital.

    ``oos_start`` (see :func:`out_of_sample`) marks where the walk-forward strategy
    first holds positions; the bars before it are the optimizer's lookback warm-up,
    shaded so the flat cash line reads as intended rather than as a stalled run.
    """
    eq = analytics.equity
    fig = go.Figure(
        go.Scatter(
            x=eq.index,
            y=eq["equity"],
            mode="lines",
            line=dict(color=INK, width=2),
            name="Strategy",
            hovertemplate="%{x|%Y-%m-%d}<br>$%{y:,.0f}<extra></extra>",
        )
    )
    bench = getattr(analytics, "benchmark_returns", None)
    if bench is not None and len(bench) and oos_start is not None:
        window = bench[bench.index > oos_start]
        if len(window):
            base = float(eq.loc[oos_start, "equity"])
            spy = (1.0 + window).cumprod() * base
            fig.add_trace(
                go.Scatter(
                    x=[oos_start, *spy.index],
                    y=[base, *spy.values],
                    mode="lines",
                    line=dict(color=MUTED, width=1.5),
                    name="SPY buy and hold",
                    hovertemplate="%{x|%Y-%m-%d}<br>$%{y:,.0f}<extra></extra>",
                )
            )
    if oos_start is not None and oos_start > eq.index[0]:
        fig.add_vrect(
            x0=eq.index[0],
            x1=oos_start,
            fillcolor=GRID,
            opacity=0.6,
            line_width=0,
            layer="below",
            annotation_text="Lookback warm-up, in cash",
            annotation_position="bottom left",
            annotation_font=dict(size=12, color=INK_SOFT),
        )
    fig.update_layout(
        title="Equity curve",
        xaxis_title="Date",
        yaxis_title="Portfolio value (USD)",
        yaxis_tickprefix="$",
        yaxis_tickformat=",.0f",
        height=400,
        template=_TPL,
    )
    return fig


def drawdown_figure(analytics) -> go.Figure:
    eq = analytics.equity["equity"]
    dd = eq / eq.cummax() - 1.0
    fig = go.Figure(
        go.Scatter(
            x=eq.index,
            y=dd,
            fill="tozeroy",
            line=dict(color=NEG, width=1.5),
            fillcolor="rgba(207, 58, 34, 0.10)",
            name="Drawdown",
            hovertemplate="%{x|%Y-%m-%d}<br>%{y:.1%}<extra></extra>",
        )
    )
    fig.update_layout(
        title="Drawdown from peak",
        margin=dict(t=56),  # single series: no legend row to make room for
        xaxis_title="Date",
        yaxis_title="Drawdown",
        yaxis_tickformat=".0%",
        height=300,
        template=_TPL,
    )
    return fig


def out_of_sample(analytics):
    """Return ``(oos_analytics, oos_start)`` for the walk-forward run.

    The rebalance strategy holds cash for its first ``lookback`` bars while the
    optimizer warms up. Metrics over the whole window would count that idle year
    as zero-return days and understate annualized return, Sharpe and Sortino, so
    the headline numbers are computed from ``oos_start``: the last all-cash bar
    before the first fill (keeping day-one P&L and costs in the window). If the
    strategy never trades, the original analytics and ``None`` come back.
    """
    eq = analytics.equity
    invested = (eq["equity"] - eq["cash"]).abs() > 1e-9
    if not invested.any():
        return analytics, None
    first = eq.index.get_loc(invested.idxmax())
    oos_start = eq.index[max(first - 1, 0)]
    bench = getattr(analytics, "benchmark_returns", None)
    oos = PerformanceAnalytics(
        eq.loc[oos_start:],
        analytics.trades,
        risk_free_rate=analytics.risk_free_rate,
        benchmark_returns=None if bench is None else bench[bench.index > oos_start],
        allow_short=getattr(analytics, "allow_short", False),
    )
    return oos, oos_start


def benchmark_total_return(analytics) -> float | None:
    """Total return of the benchmark over the analytics window, or None."""
    bench = getattr(analytics, "benchmark_returns", None)
    if bench is None or not len(bench):
        return None
    return float((1.0 + bench).prod() - 1.0)


def optimization_metric_rows(analysis, key) -> list[list[str]]:
    res = analysis["results"][key]
    m = analysis["metrics"][key]
    mc = analysis["mc_summary"]
    rows = [
        ["Objective", RESULT_LABELS.get(key, str(res.objective))],
        ["Expected return", f"{res.expected_return:.2%}"],
        ["Volatility", f"{res.volatility:.2%}"],
        ["Sharpe", f"{res.sharpe_ratio:.2f}"],
    ]
    if res.sortino_ratio is not None:
        rows.append(["Sortino", f"{res.sortino_ratio:.2f}"])
    rows += [
        ["CAGR", f"{m.cagr:.2%}"],
        ["Max drawdown", f"{m.max_drawdown:.2%}"],
        ["1Y VaR (95%)", f"${mc['var_95']:,.0f}"],
        ["1Y CVaR (95%)", f"${mc['cvar_95']:,.0f}"],
    ]
    return rows


def backtest_metric_rows(analytics) -> list[list[str]]:
    # Total Return / Sharpe / Sortino / Max Drawdown are the headline cards above;
    # this table carries the *additional* metrics so nothing is shown twice.
    rows = [
        ["CAGR", f"{analytics.annualized_return():.2%}"],
        ["Calmar", f"{analytics.calmar_ratio():.2f}"],
        ["Total trades", f"{len(analytics.trades)}"],
    ]
    if analytics.beta() is not None:
        rows += [["Beta", f"{analytics.beta():.2f}"], ["Alpha (ann.)", f"{analytics.alpha():.2%}"]]
    return rows


def _metric_card(label: str, value: str, tone: str = "", note: str | None = None) -> html.Div:
    """One headline KPI card. ``tone`` in {"", "pos", "neg"} colors the value;
    ``note`` is an optional comparison line under it (e.g. the benchmark)."""
    cls = "metric-card__value"
    if tone:
        cls += f" metric-card__value--{tone}"
    children = [
        html.Div(label, className="metric-card__label"),
        html.Div(value, className=cls),
    ]
    if note:
        children.append(html.Div(note, className="metric-card__note"))
    return html.Div(className="metric-card", children=children)


def headline_cards(analytics) -> html.Div:
    """The four KPIs shown above the charts: total return, Sharpe, Sortino, max DD.

    Pure function of the already-computed analytics object. It uses the same
    ``metrics``-backed accessors as the tables, just surfaced as cards with
    sign-aware coloring and consistent number formatting. When the analytics
    carry benchmark returns, total return is shown against the benchmark's
    return over the same window.
    """
    total = analytics.total_return()
    sharpe = analytics.sharpe_ratio()
    sortino = analytics.sortino_ratio()
    max_dd = analytics.max_drawdown()
    bench_total = benchmark_total_return(analytics)
    note = f"SPY {bench_total:+.2%} over the same period" if bench_total is not None else None
    return html.Div(
        className="metric-cards",
        children=[
            _metric_card("Total return", f"{total:+.2%}", "pos" if total >= 0 else "neg", note),
            _metric_card("Sharpe ratio", f"{sharpe:.2f}", "pos" if sharpe >= 0 else "neg"),
            _metric_card("Sortino ratio", f"{sortino:.2f}", "pos" if sortino >= 0 else "neg"),
            _metric_card("Max drawdown", f"{max_dd:.2%}", "neg"),
        ],
    )


def _table(rows: list[list[str]]):
    return html.Table(
        [html.Tbody([html.Tr([html.Td(c) for c in row]) for row in rows])],
        style={"width": "100%", "borderCollapse": "collapse"},
        className="metric-table",
    )


# --- Compute (called by the callback) ---


def optimize(tickers, start, end, risk_free_rate, objective):
    """Run the engine optimization; returns (analysis dict, result key)."""
    config = AnalysisConfig(
        tickers=tickers,
        start_date=start,
        end_date=end,
        risk_free_rate=risk_free_rate,
        objective="all",
        num_portfolios=2000,
        no_plots=True,
        export_format="none",
        # Honor offline for the optimizer half too, so a single BACKTESTING_OFFLINE=1
        # offlines the WHOLE dashboard (the optimizer uses the portfolio engine's own
        # fetch, which otherwise only reads PORTFOLIO_OFFLINE).
        offline=_offline_enabled(False),
    )
    return run_analysis(config), OBJECTIVE_TO_KEY[objective]


def backtest_optimized(tickers, start, end, objective, store=None, allow_short=False):
    """Walk-forward rebalancing backtest of the chosen objective via the engine.

    ``allow_short`` (default False = long-only, unchanged) threads straight into
    ``Portfolio(allow_short=...)``. The optimizer emits long-only target weights,
    so a short-enabled portfolio only matters once a rebalance reduces a holding
    below a prior allocation; defaulting it off preserves prior behavior.
    """
    data = YFinanceDataHandler(tickers, start, end, store=store, offline=_offline_enabled(False))
    strategy = OptimizationRebalanceStrategy(
        tickers, lookback=252, rebalance_freq=21, objective=objective
    )
    return Backtest(
        data,
        strategy,
        Portfolio(initial_capital=100_000, allow_short=allow_short),
        SimulatedExecution(),
        strategy_name=f"Dashboard {objective}",
        store=store,
        benchmark="SPY",
    ).run()


# --- App ---


def objective_options() -> list[dict[str, str]]:
    """Dropdown options for the objective selector (label/value pairs)."""
    return [{"label": RESULT_LABELS[OBJECTIVE_TO_KEY[k]], "value": k} for k in OBJECTIVE_TO_KEY]


def _field(label: str, control, hint: str | None = None) -> html.Div:
    """A labelled control with an optional caption/tooltip line."""
    children = [html.Label(label), control]
    if hint:
        children.append(html.Span(hint, className="hint"))
    return html.Div(className="field", children=children)


def _control_group(legend: str, children: list) -> html.Div:
    return html.Div(
        className="control-group",
        children=[
            html.Div(legend, className="control-group__legend"),
            html.Div(className="control-group__body", children=children),
        ],
    )


REPO_URL = "https://github.com/nicholim/quant-lab/tree/main/packages/backtesting"


def _header() -> html.Header:
    offline = _offline_enabled(False)
    return html.Header(
        className="app-header",
        children=[
            html.Div(
                className="app-header__brand",
                children=[
                    html.Span("Portfolio Lab", className="app-header__title"),
                    html.Span(
                        "Optimize a portfolio, then walk-forward backtest it",
                        className="app-header__subtitle",
                    ),
                ],
            ),
            html.Div(
                className="app-header__meta",
                children=[
                    html.Span(
                        "Historical data, 2020 to 2024" if offline else "Live market data",
                        className="app-header__status",
                        title=(
                            "Runs offline on bundled daily prices (Yahoo Finance, split and "
                            "dividend adjusted) for "
                            + ", ".join(OFFLINE_TICKERS)
                            + " and SPY, 2020 to 2024. Not a live market feed."
                            if offline
                            else "Results use market data fetched from yfinance at run time."
                        ),
                    ),
                    html.A(
                        "View code ↗",
                        href=REPO_URL,
                        target="_blank",
                        rel="noopener noreferrer",
                        className="app-header__link",
                    ),
                ],
            ),
        ],
    )


def _sidebar() -> html.Aside:
    return html.Aside(
        className="sidebar",
        children=[
            html.Div(
                className="sidebar__body",
                children=[
                    _control_group(
                        "Universe and window",
                        [
                            _field(
                                "Tickers",
                                dcc.Input(id="tickers", value="AAPL, MSFT, JPM, AMZN", type="text"),
                                (
                                    "Offline data covers " + ", ".join(OFFLINE_TICKERS)
                                    if _offline_enabled(False)
                                    else "Comma-separated symbols, e.g. AAPL, MSFT, JPM"
                                ),
                            ),
                            _field(
                                "Start date", dcc.Input(id="start", value="2020-01-01", type="text")
                            ),
                            _field(
                                # Covers the whole bundled fixture (2020-2024): one warm-up
                                # year, then four out-of-sample years.
                                "End date",
                                dcc.Input(id="end", value="2025-01-01", type="text"),
                            ),
                            _field(
                                "Risk-free rate",
                                dcc.Input(
                                    id="rf", value=0.02, type="number", step=0.005, min=0, max=0.2
                                ),
                                "Annual, as a decimal (0.02 is 2%), used for Sharpe",
                            ),
                        ],
                    ),
                    _control_group(
                        "Strategy",
                        [
                            _field(
                                "Objective",
                                dcc.Dropdown(
                                    id="objective",
                                    # Risk parity by default: it sizes positions from
                                    # volatility and correlation only. Return-driven
                                    # objectives (max Sharpe, Sortino) lean on trailing
                                    # mean estimates, which are noisy out of sample.
                                    value="risk_parity",
                                    clearable=False,
                                    className="dash-dropdown",
                                    options=objective_options(),
                                ),
                                "What the optimizer targets at each rebalance",
                            ),
                            _field(
                                "Positions",
                                dcc.Checklist(
                                    id="allow-short",
                                    options=[{"label": " Allow short selling", "value": "short"}],
                                    value=[],  # default off = long-only (unchanged behavior)
                                ),
                                "Off means long-only",
                            ),
                        ],
                    ),
                    _control_group(
                        "Rebalance",
                        [
                            html.P(
                                className="hint",
                                children="Every 21 trading days on a 252-day lookback, "
                                "$100,000 starting capital, benchmarked against SPY",
                            )
                        ],
                    ),
                    html.Button("Run analysis", id="run", n_clicks=0, className="btn-run"),
                    html.Div(id="status", className="status-line"),
                ],
            ),
        ],
    )


def _empty_state(title: str, body: str, steps: list[str] | None = None) -> html.Div:
    children = [html.H4(title), html.Div(body)]
    if steps:
        children.append(
            html.Ol(
                className="empty-state__steps",
                children=[html.Li(s) for s in steps],
            )
        )
    return html.Div(className="empty-state", children=children)


def _placeholder_figure(message: str = "No results to display.") -> go.Figure:
    """A clean, axis-free canvas with one centered hint.

    Used as the INITIAL figure for every graph and as the empty/error return
    from the callback, so a chart never shows bare default Plotly ``-1..6`` axes
    before (or instead of) real data.
    """
    fig = go.Figure(layout=go.Layout(template=_TPL))
    fig.update_layout(
        height=240,
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
        margin=dict(l=24, r=24, t=24, b=24),
        annotations=[
            dict(
                text=message,
                xref="paper",
                yref="paper",
                x=0.5,
                y=0.5,
                showarrow=False,
                font=dict(size=13, color=INK_SOFT),
            )
        ],
    )
    return fig


def weights_list(result, tickers) -> html.Div:
    """Optimized weights as a ranked list with thin bars (largest first).

    A full chart for four numbers is noise; a short ranked list reads faster and
    sits beside the frontier. Zero weights stay listed (muted) so every ticker in
    the universe is accounted for.
    """
    pairs = sorted(zip(tickers, result.weights, strict=False), key=lambda tw: -abs(tw[1]))
    top = max((abs(w) for _, w in pairs), default=0.0) or 1.0
    rows = []
    for ticker, w in pairs:
        muted = abs(w) < 0.0005
        rows.append(
            html.Li(
                className="weights__row" + (" weights__row--zero" if muted else ""),
                children=[
                    html.Span(ticker, className="weights__ticker"),
                    html.Span(
                        className="weights__track",
                        children=html.Span(
                            className="weights__bar",
                            style={"width": f"{abs(w) / top * 100:.1f}%"},
                        ),
                    ),
                    html.Span(f"{w:.1%}", className="weights__value"),
                ],
            )
        )
    return html.Div(
        className="panel panel--padded",
        children=[
            html.Div("Weights", className="panel__title"),
            html.P("Optimized on the full window", className="panel__caption"),
            html.Ol(className="weights", children=rows),
        ],
    )


def run_heading(objective: str, tickers: list[str], analytics, oos_start) -> tuple[str, str]:
    """Title and one-line description for the current run."""
    name = RESULT_LABELS.get(OBJECTIVE_TO_KEY.get(objective, objective), objective)
    names = ", ".join(tickers[:-1]) + f" and {tickers[-1]}" if len(tickers) > 1 else tickers[0]
    end = analytics.equity.index[-1]
    if oos_start is None:
        return f"{name} on {names}", "The strategy never traded in this window"
    return (
        f"{name} on {names}",
        f"Walk-forward backtest, out-of-sample from {oos_start:%b} {oos_start.day}, "
        f"{oos_start:%Y} to {end:%b} {end.day}, {end:%Y}",
    )


def _panel_graph(graph_id: str, message: str) -> html.Div:
    return html.Div(
        className="panel",
        children=dcc.Graph(
            id=graph_id,
            figure=_placeholder_figure(message),
            config={"displayModeBar": False},
        ),
    )


def build_app() -> Dash:
    app = Dash(
        __name__,
        title="Portfolio Lab: optimizer and backtester",
        external_stylesheets=[
            "https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400;500;600&display=swap"
        ],
    )
    app.layout = html.Div(
        children=[
            _header(),
            html.Div(
                className="app-shell",
                children=[
                    _sidebar(),
                    html.Main(
                        className="content",
                        children=[
                            html.Div(
                                className="run-heading",
                                children=[
                                    html.H1(id="run-title", className="run-heading__title"),
                                    html.P(id="run-subtitle", className="run-heading__subtitle"),
                                ],
                            ),
                            html.Div(id="alert"),
                            dcc.Loading(
                                type="default",
                                color=INK,
                                children=html.Div(
                                    className="results",
                                    children=[
                                        html.Div(id="headline"),
                                        _panel_graph("equity", "Running the default analysis"),
                                        html.Div(
                                            className="results__row",
                                            children=[
                                                _panel_graph("frontier", ""),
                                                html.Div(
                                                    className="results__side",
                                                    children=[
                                                        html.Div(id="weights"),
                                                        html.Div(id="opt-metrics"),
                                                    ],
                                                ),
                                            ],
                                        ),
                                        html.Div(
                                            className="results__row",
                                            children=[
                                                _panel_graph("drawdown", ""),
                                                html.Div(
                                                    id="bt-metrics", className="results__side"
                                                ),
                                            ],
                                        ),
                                    ],
                                ),
                            ),
                        ],
                    ),
                ],
            ),
        ],
    )

    @app.callback(
        Output("frontier", "figure"),
        Output("weights", "children"),
        Output("opt-metrics", "children"),
        Output("headline", "children"),
        Output("equity", "figure"),
        Output("drawdown", "figure"),
        Output("bt-metrics", "children"),
        Output("alert", "children"),
        Output("status", "children"),
        Output("run-title", "children"),
        Output("run-subtitle", "children"),
        Input("run", "n_clicks"),
        State("tickers", "value"),
        State("start", "value"),
        State("end", "value"),
        State("rf", "value"),
        State("objective", "value"),
        State("allow-short", "value"),
        # Runs once on page load so visitors land on real results, not an empty form.
    )
    def _run(_n, tickers_raw, start, end, rf, objective, allow_short_value):
        tickers = [t.strip().upper() for t in (tickers_raw or "").split(",") if t.strip()]
        allow_short = "short" in (allow_short_value or [])
        empty = _placeholder_figure()

        def _fail(alert, title, body, status):
            es = _empty_state(title, body)
            return (empty, None, es, None, empty, empty, None, alert, status, title, body)

        if not tickers:
            alert = html.Div(
                "Enter at least one ticker symbol to run an analysis.",
                className="alert alert--info",
            )
            return _fail(alert, "No analysis yet", "Set your inputs and press Run analysis", "")

        try:
            store = DataStore("data/dashboard.duckdb")
            try:
                analysis, key = optimize(tickers, start, end, float(rf), objective)
                analytics = backtest_optimized(
                    tickers, start, end, objective, store=store, allow_short=allow_short
                )
            finally:
                store.close()
        except MarketDataError as exc:
            # Data-layer failure (bad ticker, no rows, network down): a clean,
            # actionable in-UI alert instead of a stack trace / HTTP 500.
            alert = html.Div(
                [
                    html.Strong("Could not load market data. "),
                    f"{exc} ",
                    html.Span(
                        "Check the symbols and dates. Offline, only the bundled tickers "
                        "and 2020 to 2024 are available.",
                    ),
                ],
                className="alert alert--error",
            )
            return _fail(alert, "Data unavailable", "Resolve the issue above and run again", "")
        except Exception as exc:  # surface any other error in the UI rather than 500ing
            alert = html.Div(
                [html.Strong("Run failed. "), str(exc)], className="alert alert--error"
            )
            return _fail(alert, "Something went wrong", "See the message above", "")

        chosen = analysis["results"][key]
        oos, oos_start = out_of_sample(analytics)
        title, subtitle = run_heading(objective, tickers, analytics, oos_start)
        oos_note = (
            html.P(
                "Metrics cover the out-of-sample period only. The first 252 trading days "
                "train the optimizer, in cash.",
                className="metric-cards__note",
            )
            if oos_start is not None
            else None
        )
        return (
            frontier_figure(analysis["frontier"], analysis["results"], chosen=key),
            weights_list(chosen, tickers),
            html.Div(
                className="panel panel--padded",
                children=[
                    html.Div("Optimized portfolio", className="panel__title"),
                    _table(optimization_metric_rows(analysis, key)),
                ],
            ),
            [headline_cards(oos), oos_note],
            equity_figure(analytics, oos_start),
            drawdown_figure(analytics),  # full window so its x-axis lines up with the equity chart
            html.Div(
                className="panel panel--padded",
                children=[
                    html.Div("Additional metrics", className="panel__title"),
                    _table(backtest_metric_rows(oos)),
                ],
            ),
            None,  # clear any prior alert on success
            f"Last run: {len(tickers)} assets, {RESULT_LABELS.get(key, key).lower()}"
            f"{', short selling on' if allow_short else ''}",
            title,
            subtitle,
        )

    return app


app = build_app()
server = app.server  # WSGI entry point for gunicorn: `gunicorn dashboard:server`


if __name__ == "__main__":
    # Local dev server. In production use gunicorn (see DEPLOY.md).
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 8050)), debug=True)
