import type { Dashboard } from '../api/dashboard'

export function ConsensusCard({ data }: { data: Dashboard }) {
  const c = data.consensus
  return (
    <div className="card" data-testid="consensus">
      <h3>Strategy agreement</h3>
      <p>
        {c.buy} buy, {c.sell} sell, {c.neutral} neutral of {c.available} available
        ({c.total} strategies).
      </p>
      <p className="muted">
        Overall direction needs {c.threshold} agreeing strategies. State: {c.state}
        {c.direction ? ` (${c.direction})` : ''}.
      </p>
    </div>
  )
}

export function FinalSignalCard({ data }: { data: Dashboard }) {
  const fs = data.final_signal
  const p = fs.probability
  return (
    <div className="card final" data-testid="final-signal">
      <h3>Final signal</h3>
      {fs.direction ? (
        <p className={`direction ${fs.direction.toLowerCase()}`}>{fs.direction}</p>
      ) : (
        <p className="direction none">NO SIGNAL</p>
      )}
      <p className="muted">
        {data.asset.canonical_symbol ?? `active ${data.asset.active_id}`} · expiration{' '}
        {data.expiration} · timeframe {data.timeframe}
      </p>
      {/* Only a lower 95% confidence bound may be shown; any other value is withheld. */}
      <p data-testid="probability">
        {p.value !== null && p.statistic === 'lower_95_bound'
          ? `Lower 95% bound: ${(p.value * 100).toFixed(1)}%`
          : 'Probability: not validated'}
      </p>
      <p className="reason">{p.reason}</p>
    </div>
  )
}
