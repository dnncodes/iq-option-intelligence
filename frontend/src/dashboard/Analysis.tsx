import type { Dashboard, Performance } from '../api/dashboard'

export function PerformancePanel({ perf }: { perf: Performance | null }) {
  if (!perf) return <p className="muted">Loading history...</p>
  const s = perf.summary
  if (s.decided === 0) {
    return <p>No decided trades yet for Strategy 1 at {perf.expiration}.</p>
  }
  const rate = s.win_rate === null ? 'n/a' : `${(s.win_rate * 100).toFixed(1)}%`
  const ci = s.interval ? `${(s.interval[0] * 100).toFixed(1)}% to ${(s.interval[1] * 100).toFixed(1)}%` : 'n/a'
  return (
    <div data-testid="performance">
      <p>Strategy 1 at {perf.expiration}: {s.decided} decided trades ({s.wins} wins, {s.losses} losses, {s.ties} ties excluded, {s.unresolved} unresolved).</p>
      <p>Observed win rate {rate}, 95% interval {ci}.</p>
      {s.decided < 200 && <p className="reason">Not validated: fewer than 200 decided trades.</p>}
    </div>
  )
}

export function TechnicalPanel({ data }: { data: Dashboard }) {
  return (
    <ul>
      {data.strategies.slice(0, 3).map((s) => (
        <li key={s.strategy_id}>{s.strategy_id.replace('_', ' ')}: {s.status}{s.direction ? ` (${s.direction})` : ''}</li>
      ))}
    </ul>
  )
}

export function MlPanel() {
  return <p className="muted">Not built yet (phase 8). No model output is shown.</p>
}

export function OpportunitiesPanel({ data }: { data: Dashboard }) {
  return (
    <section className="card" aria-label="Top opportunities" data-testid="opportunities">
      <h3>Top 5 trading opportunities</h3>
      <p className="reason">{data.top_opportunities.reason}</p>
    </section>
  )
}
