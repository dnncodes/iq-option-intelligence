import type { Performance } from '../api/dashboard'
import { interval95, pct } from '../lib/format'
import { Panel } from '../ui/parts'

export function EvidencePanel({ perf }: { perf: Performance | null }) {
  const body = () => {
    if (!perf) return <p className="muted">Loading history...</p>
    const s = perf.summary
    if (s.decided === 0) return <p>No decided trades yet for Strategy 1 at {perf.expiration}.</p>
    return (
      <div data-testid="performance">
        <p>
          {s.decided} decided trades at {perf.expiration} ({s.wins} wins, {s.losses} losses,{' '}
          {s.ties} ties excluded, {s.unresolved} unresolved).
        </p>
        <p>Observed win rate {pct(s.win_rate)}, 95% interval {interval95(s.interval)}.</p>
        {s.decided < 200 && <p className="reason">Not validated: fewer than 200 decided trades.</p>}
      </div>
    )
  }
  return <Panel title="Strategy 1 evidence · this asset" aside="replay on stored candles">{body()}</Panel>
}
