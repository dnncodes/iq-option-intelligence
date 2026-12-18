import type { StrategyCard } from '../api/dashboard'

const DIRECTION_CLASS: Record<string, string> = { BUY: 'buy', SELL: 'sell', NEUTRAL: 'neutral' }

// Each card shows only what the platform produced. No strength gauge is drawn because no
// strength value exists yet.
export function StrategyGrid({ strategies }: { strategies: StrategyCard[] }) {
  return (
    <section className="strategy-grid" aria-label="Strategies">
      {strategies.map((s) => (
        <article key={s.strategy_id} className={`card strategy status-${s.status.toLowerCase()}`}
          data-testid={`card-${s.strategy_id}`}>
          <h3>{s.strategy_id.replace('_', ' ')}</h3>
          <p className="muted">{s.name}</p>
          {s.status === 'AVAILABLE' && s.direction && (
            <p className={`direction ${DIRECTION_CLASS[s.direction]}`}>{s.direction}</p>
          )}
          {s.status === 'INSUFFICIENT_DATA' && (
            <p className="state">Insufficient data</p>
          )}
          {s.status === 'NOT_IMPLEMENTED' && (
            <p className="state">Not implemented</p>
          )}
          {s.reason && <p className="reason">{s.reason}</p>}
        </article>
      ))}
    </section>
  )
}
