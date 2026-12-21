// Trends over time: three small pure-SVG line charts, one row per daily snapshot.
// Server component, no chart library and no client JavaScript.

export type HistoryDay = {
  date: string;
  registry_entries: number;
  verified: number;
  verified_share: number | null;
  median_context_tax: number | null;
  no_error: number;
  no_error_share: number | null;
  top_no_error_publisher: string | null;
  top_no_error_publisher_count: number;
  top_no_error_publisher_share: number | null;
};

type Series = {
  key: "verified_share" | "median_context_tax" | "no_error_share";
  title: string;
  sub: string;
  color: string;
  tone: "ink" | "warn" | "bad";
  format: (v: number) => string;
  ticks: (lo: number, hi: number) => number[];
};

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;
const tokens = (v: number) => Math.round(v).toLocaleString("en-US");

const SERIES: Series[] = [
  {
    key: "verified_share",
    title: "Verified share",
    sub: "verified servers / registry entries",
    color: "var(--c-ink)",
    tone: "ink",
    format: pct,
    ticks: (lo, hi) => [lo, (lo + hi) / 2, hi],
  },
  {
    key: "median_context_tax",
    title: "Median context tax",
    sub: "tokens per turn, verified servers",
    color: "var(--c-warn)",
    tone: "warn",
    format: tokens,
    ticks: (lo, hi) => [lo, (lo + hi) / 2, hi],
  },
  {
    key: "no_error_share",
    title: "No-error share",
    sub: "invalid call answered with no error signal",
    color: "var(--c-bad)",
    tone: "bad",
    format: pct,
    ticks: (lo, hi) => [lo, (lo + hi) / 2, hi],
  },
];

// Chart geometry from the Warm Technical Ledger design: a taller plot, roomier axis
// labels, an end dot on the latest snapshot, and two in-between date labels.
const W = 440;
const H = 236;
const PAD = { top: 14, right: 14, bottom: 30, left: 66 };
const MID_DATES = ["2026-11-23", "2026-12-07"];

const dayNumber = (d: string) => Date.parse(`${d}T00:00:00Z`) / 86_400_000;
const shortDate = (d: string) =>
  new Date(`${d}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });

function niceBounds(values: number[], zeroBased: boolean): [number, number] {
  const lo = zeroBased ? 0 : Math.min(...values);
  const hi = Math.max(...values);
  if (zeroBased) return [0, hi * 1.15 || 1];
  const span = hi - lo || Math.abs(hi) * 0.1 || 1;
  return [Math.max(0, lo - span * 0.15), hi + span * 0.15];
}

function Chart({ days, s }: { days: HistoryDay[]; s: Series }) {
  const points = days
    .map((d) => ({ date: d.date, t: dayNumber(d.date), v: d[s.key] }))
    .filter((p): p is { date: string; t: number; v: number } => typeof p.v === "number");
  if (points.length < 2) return null;

  // The no-error share starts near zero, so it gets a zero baseline; the other two
  // vary in a narrow band, so their axes are zoomed to show the movement.
  const [yLo, yHi] = niceBounds(
    points.map((p) => p.v),
    s.key === "no_error_share",
  );
  const t0 = points[0].t;
  const t1 = points[points.length - 1].t;
  const x = (t: number) => PAD.left + ((t - t0) / (t1 - t0 || 1)) * (W - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + (1 - (v - yLo) / (yHi - yLo || 1)) * (H - PAD.top - PAD.bottom);

  // A missing day (a run that did not happen) breaks the line instead of bridging it.
  const segments: string[] = [];
  let current: string[] = [];
  points.forEach((p, i) => {
    if (i > 0 && p.t - points[i - 1].t > 1) {
      segments.push(current.join(" "));
      current = [];
    }
    current.push(`${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`);
  });
  segments.push(current.join(" "));

  const last = points[points.length - 1];
  const first = points[0];

  const midLabels = MID_DATES.map((d) => points.find((p) => p.date === d)).filter(
    (p): p is { date: string; t: number; v: number } => p !== undefined && p !== first && p !== last,
  );

  return (
    <figure className={`trend tone-${s.tone}`}>
      <figcaption>
        <span className="trend-title">
          <i />
          {s.title}
        </span>
        <b>{s.format(last.v)}</b>
        <small>{s.sub}</small>
      </figcaption>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`${s.title} from ${first.date} to ${last.date}: ${s.format(first.v)} to ${s.format(last.v)}`}
      >
        {s.ticks(yLo, yHi).map((t, i) => (
          <g key={t}>
            <line
              x1={PAD.left}
              x2={W - PAD.right}
              y1={y(t)}
              y2={y(t)}
              className={i === 0 ? "trend-grid base" : "trend-grid"}
            />
            <text x={PAD.left - 10} y={y(t) + 4} textAnchor="end" className="trend-tick halo">
              {s.format(t)}
            </text>
          </g>
        ))}
        {segments.map((pts, i) => (
          <polyline
            key={i}
            points={pts}
            fill="none"
            stroke={s.color}
            strokeWidth={1.8}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        ))}
        {/* Per-day hover tooltips stay, as invisible hit targets on the line. */}
        {points.map((p) => (
          <circle key={p.date} cx={x(p.t)} cy={y(p.v)} r={5} fill="transparent">
            <title>{`${p.date}: ${s.format(p.v)}`}</title>
          </circle>
        ))}
        <circle cx={x(last.t)} cy={y(last.v)} r={6.5} fill={s.color} opacity={0.18} />
        <circle
          cx={x(last.t)}
          cy={y(last.v)}
          r={3.4}
          fill={s.color}
          stroke="var(--chart-bg)"
          strokeWidth={1.5}
        />
        <text x={PAD.left} y={H - 8} className="trend-tick">
          {shortDate(first.date)}
        </text>
        {midLabels.map((p) => (
          <text key={p.date} x={x(p.t)} y={H - 8} textAnchor="middle" className="trend-tick">
            {shortDate(p.date)}
          </text>
        ))}
        <text x={W - PAD.right} y={H - 8} textAnchor="end" className="trend-tick">
          {shortDate(last.date)}
        </text>
      </svg>
    </figure>
  );
}

export default function Trends({ days }: { days: HistoryDay[] }) {
  if (days.length < 2) return null;
  return (
    <div className="trends">
      {SERIES.map((s) => (
        <Chart key={s.key} days={days} s={s} />
      ))}
    </div>
  );
}
