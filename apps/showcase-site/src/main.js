import "./style.css";
import { projects, REPO_URL } from "./projects.js";
import depth from "./depth-snapshot.json";

// All projects live in one monorepo; deep-link into each project's subtree.
const githubUrl = (p) => `${REPO_URL}/tree/main/${p.path}`;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function arrow() {
  const s = el("span", "arrow", "↗");
  s.setAttribute("aria-hidden", "true");
  return s;
}

const fmtQty = (n) => n.toLocaleString("en-US");
const fmtPx = (n) => n.toFixed(2);

/**
 * Cumulative depth chart drawn from a real engine snapshot (src/depth-snapshot.json,
 * exported by scripts/export_depth.py). Bids in ink, asks in the accent, stepped
 * outward from the touch.
 */
function depthChart(d) {
  const W = 480;
  const H = 200;
  const pad = { l: 1, r: 1, t: 8, b: 1 };
  const bids = [...d.bids].sort((a, b) => b[0] - a[0]); // best first
  const asks = [...d.asks].sort((a, b) => a[0] - b[0]);

  const cum = (levels) => {
    let c = 0;
    return levels.map(([p, q]) => [p, (c += q)]);
  };
  const cb = cum(bids);
  const ca = cum(asks);
  const minP = cb[cb.length - 1][0];
  const maxP = ca[ca.length - 1][0];
  const maxQ = Math.max(cb[cb.length - 1][1], ca[ca.length - 1][1]);

  const x = (p) => pad.l + ((p - minP) / (maxP - minP)) * (W - pad.l - pad.r);
  const y = (q) => H - pad.b - (q / maxQ) * (H - pad.t - pad.b);
  const base = y(0);

  const stepPath = (levels, edge) => {
    const pts = [[x(levels[0][0]), base]];
    let prevQ = 0;
    levels.forEach(([p, q], i) => {
      const xp = x(p);
      if (i > 0) pts.push([xp, y(prevQ)]);
      pts.push([xp, y(q)]);
      prevQ = q;
    });
    pts.push([x(edge), y(prevQ)], [x(edge), base]);
    return pts.map(([px, py], i) => `${i ? "L" : "M"}${px.toFixed(1)},${py.toFixed(1)}`).join("");
  };

  const bidPath = stepPath(cb, minP);
  const askPath = stepPath(ca, maxP);
  const mid = (d.bestBid + d.bestAsk) / 2;
  const totalBid = cb[cb.length - 1][1];
  const totalAsk = ca[ca.length - 1][1];

  const svg = `
<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Cumulative order-book depth from the C++ matching engine: ${fmtQty(totalBid)} shares bid below ${fmtPx(d.bestBid)}, ${fmtQty(totalAsk)} shares offered above ${fmtPx(d.bestAsk)}.">
  <line x1="${pad.l}" y1="${base}" x2="${W - pad.r}" y2="${base}" class="depth__axis"/>
  <line x1="${x(mid)}" y1="${pad.t - 8}" x2="${x(mid)}" y2="${base}" class="depth__mid"/>
  <path d="${bidPath}Z" class="depth__bid-fill"/>
  <path d="${bidPath}" class="depth__bid-line"/>
  <path d="${askPath}Z" class="depth__ask-fill"/>
  <path d="${askPath}" class="depth__ask-line"/>
</svg>`;
  return { svg, totalBid, totalAsk, minP, maxP, midPct: (x(mid) / W) * 100 };
}

function renderMasthead() {
  const head = el("header", "masthead");

  const block = el("div", "masthead__block");
  block.appendChild(el("h1", "masthead__title", "Five focused tools for systematic trading"));
  block.appendChild(
    el(
      "p",
      "masthead__lede",
      "An event-driven backtester, a market-data pipeline, an options pricer, a C++ " +
        "order-book matching engine, and a portfolio optimizer. Each does one job in a " +
        "trading stack and does it properly: tested and runnable, with the engines benchmarked."
    )
  );

  const meta = el("p", "masthead__meta");
  const repo = el("a", "masthead__repo");
  repo.href = REPO_URL;
  repo.target = "_blank";
  repo.rel = "noopener noreferrer";
  repo.append(document.createTextNode("nicholim/quant-lab"), arrow());
  meta.append(repo, el("span", null, "One monorepo, Python and C++"));
  block.appendChild(meta);

  // Labels live in HTML (not SVG text) so they stay readable at every width.
  const c = depthChart(depth);
  const figure = el("figure", "masthead__figure");
  const legend = el("div", "depth__legend");
  legend.append(
    el("span", "depth__key depth__key--bid", `Bids ${fmtQty(c.totalBid)}`),
    el("span", "depth__key depth__key--ask", `Asks ${fmtQty(c.totalAsk)}`)
  );
  const chart = el("div", "depth");
  chart.innerHTML = c.svg;
  const ticks = el("div", "depth__ticks");
  const touch = el("span", "depth__tick depth__tick--mid", `${fmtPx(depth.bestBid)} / ${fmtPx(depth.bestAsk)}`);
  touch.style.left = `${c.midPct.toFixed(2)}%`;
  ticks.append(el("span", "depth__tick", fmtPx(c.minP)), touch, el("span", "depth__tick", fmtPx(c.maxP)));
  figure.append(legend, chart, ticks);
  figure.appendChild(
    el(
      "figcaption",
      "masthead__caption",
      `Cumulative depth over the top ${depth.bids.length} price levels each side, after ` +
        `${fmtQty(depth.orders)} simulated orders through the C++ engine ` +
        `(${fmtQty(depth.trades)} fills, seed ${depth.seed})`
    )
  );

  head.append(block, figure);
  return head;
}

function renderLatencyTable(latency) {
  const wrap = el("figure", "proj__figure");
  const table = el("table", "latency");
  const thead = el("thead");
  const hr = el("tr");
  ["", ...latency.columns].forEach((c, i) => hr.appendChild(el("th", i ? "num" : null, c)));
  thead.appendChild(hr);
  const tbody = el("tbody");
  latency.rows.forEach((r) => {
    const tr = el("tr");
    tr.appendChild(el("th", null, r.label));
    r.values.forEach((v) => tr.appendChild(el("td", "num", v)));
    tbody.appendChild(tr);
  });
  table.append(thead, tbody);
  wrap.appendChild(table);
  wrap.appendChild(el("figcaption", "proj__figcaption", latency.caption));
  return wrap;
}

function renderRow(p) {
  const row = el("li", "proj");
  row.id = p.repo;

  // --- Main column ---
  const main = el("div", "proj__main");
  main.appendChild(el("h2", "proj__title", p.title));
  main.appendChild(el("p", "proj__tagline", p.tagline));
  main.appendChild(el("p", "proj__summary", p.summary));

  if (p.latency) main.appendChild(renderLatencyTable(p.latency));

  // Comparison (expandable)
  const vs = el("details", "proj__vs");
  const summary = el("summary", "proj__vs-summary");
  summary.append(document.createTextNode("Compared to "), el("span", "proj__vs-names", p.versus.vs));
  vs.appendChild(summary);
  vs.appendChild(el("p", "proj__vs-note", p.versus.note));
  main.appendChild(vs);

  main.appendChild(el("p", "proj__stack", p.stack.join(", ")));

  // --- Rail (proof figures + actions) ---
  const rail = el("aside", "proj__rail");

  const metrics = el("ul", "metrics");
  p.metrics.forEach((m, mi) => {
    metrics.appendChild(el("li", mi === 0 ? "metric metric--lead" : "metric", m));
  });
  rail.appendChild(metrics);

  const actions = el("div", "proj__actions");
  if (p.liveDemo) {
    const demo = el("a", "act act--primary");
    demo.href = p.demoUrl;
    demo.target = "_blank";
    demo.rel = "noopener noreferrer";
    demo.append(document.createTextNode("Open demo"), arrow());
    actions.appendChild(demo);
  } else if (p.demoStatus) {
    actions.appendChild(el("p", "proj__note", p.demoStatus));
  }

  const code = el("a", "act act--ghost");
  code.href = githubUrl(p);
  code.target = "_blank";
  code.rel = "noopener noreferrer";
  code.append(document.createTextNode("View code"), arrow());
  actions.appendChild(code);

  rail.appendChild(actions);

  row.append(main, rail);
  return row;
}

function init() {
  const app = document.getElementById("app");
  app.appendChild(renderMasthead());

  const list = el("ol", "ledger");
  projects.forEach((p) => list.appendChild(renderRow(p)));
  app.appendChild(list);
}

init();
