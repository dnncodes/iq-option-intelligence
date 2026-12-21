import type { Performance } from '../api/dashboard'
import { interval95, pct } from '../lib/format'
import { Panel } from '../ui/parts'

// Same floor the backend uses before it shows any win rate (QUALITY.min_decided).
export const MIN_DECIDED = 200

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
        {s.decided >= MIN_DECIDED ? (
          <p>Observed win rate {pct(s.win_rate)}, 95% interval {interval95(s.interval)}.</p>
        ) : (
          <p className="reason">
            Win rate withheld: {s.decided} of {MIN_DECIDED} decided trades. A rate from so few
            trades says nothing about the strategy.
          </p>
        )}
      </div>
    )
  }
  return <Panel title="Strategy 1 evidence · this asset" aside="replay on stored candles">{body()}</Panel>
}
