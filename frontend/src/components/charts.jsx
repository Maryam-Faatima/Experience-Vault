import { KIND_COLOR } from './ui.jsx'

const LANES = ['work', 'project', 'education', 'certificate', 'other']

// Entries on a time axis, one lane per kind, joined in date order: the vault as one evidence trail.
export function EvidenceTrail({ entries }) {
  const pts = entries
    .map((e) => ({ e, y: parseInt((e.start || e.end || '').slice(0, 4), 10) }))
    .filter((p) => !Number.isNaN(p.y))
    .sort((a, b) => (a.e.start || '').localeCompare(b.e.start || ''))
  if (!pts.length) return <p className="muted">Dated entries will appear here once you confirm them.</p>
  const years = pts.map((p) => p.y)
  const lo = Math.min(...years)
  const hi = Math.max(...years, lo + 1)
  const W = 560, H = 220, L = 86, R = 16, T = 16, B = 30
  const x = (y, i) => L + ((y - lo) / (hi - lo)) * (W - L - R) + ((i % 3) - 1) * 6
  const laneY = (k) => T + (Math.max(0, LANES.indexOf(k)) + 0.5) * ((H - T - B) / LANES.length)
  const coords = pts.map((p, i) => [x(p.y, i), laneY(p.e.kind), p])
  const ticks = []
  for (let y = lo; y <= hi; y += Math.max(1, Math.ceil((hi - lo) / 6))) ticks.push(y)
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Timeline of vault entries by kind">
      {LANES.map((k) => (
        <g key={k}>
          <line x1={L} x2={W - R} y1={laneY(k)} y2={laneY(k)} className="grid" />
          <text x={0} y={laneY(k) + 4} className="axis">{k}</text>
        </g>
      ))}
      {ticks.map((t) => <text key={t} x={x(t, 1)} y={H - 8} textAnchor="middle" className="axis">{t}</text>)}
      <polyline points={coords.map(([cx, cy]) => `${cx},${cy}`).join(' ')} className="trail" />
      {coords.map(([cx, cy, p]) => (
        <circle key={p.e.id} cx={cx} cy={cy} r="6" fill={KIND_COLOR[p.e.kind] || KIND_COLOR.other}>
          <title>{`${p.e.title} (${p.e.start || '?'} to ${p.e.end || 'now'})`}</title>
        </circle>
      ))}
    </svg>
  )
}

// Live model calls vs cache hits per day.
export function UsageBars({ daily }) {
  if (!daily?.length) return <p className="muted">No model calls in the last 7 days.</p>
  const W = 560, H = 200, L = 30, B = 26, T = 10
  const max = Math.max(...daily.map((d) => d.calls), 1)
  const bw = (W - L) / daily.length
  const h = (v) => ((H - B - T) * v) / max
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Model calls per day">
      <text x={0} y={T + 8} className="axis">{max}</text>
      <line x1={L} x2={W} y1={H - B} y2={H - B} className="grid" />
      {daily.map((d, i) => {
        const live = d.calls - d.cache_hits
        const bx = L + i * bw + bw * 0.2
        return (
          <g key={d.date}>
            <rect x={bx} width={bw * 0.6} y={H - B - h(live)} height={h(live)} fill="var(--orange)" rx="3">
              <title>{`${d.date}: ${live} live calls`}</title>
            </rect>
            <rect x={bx} width={bw * 0.6} y={H - B - h(d.calls)} height={h(d.cache_hits)} fill="var(--mint)" rx="3">
              <title>{`${d.date}: ${d.cache_hits} answered from cache`}</title>
            </rect>
            <text x={bx + bw * 0.3} y={H - 8} textAnchor="middle" className="axis">{d.date.slice(5)}</text>
          </g>
        )
      })}
    </svg>
  )
}
