import type { Cadence, Dashboard } from '../api/dashboard'
import { displaySymbol } from '../lib/symbol'
import { balance, gaugeLabel } from '../lib/gauge'
import { Panel } from '../ui/parts'

export function Gauge({ consensus }: { consensus: Dashboard['consensus'] }) {
  const b = balance(consensus)
  const label = gaugeLabel(consensus)
  return (
    <div className="gauge">
      <svg viewBox="0 0 200 112" role="img"
        aria-label={`Strategy agreement gauge: ${label}`}>
        <path d="M 20 100 A 80 80 0 0 1 100 20" className="arc sell" />
        <path d="M 100 20 A 80 80 0 0 1 180 100" className="arc buy" />
        {b !== null && (
          <g transform={`rotate(${b * 90} 100 100)`}>
            <line x1="100" y1="100" x2="100" y2="30" className="needle" />
          </g>
        )}
        <circle cx="100" cy="100" r="5" className="hub" />
      </svg>
      <strong className={`gauge-label ${label === 'BUY' ? 'buy' : label === 'SELL' ? 'sell' : 'neutral'}`}>
        {label}
      </strong>
    </div>
  )
}

export function FinalSignal({ data }: { data: Dashboard }) {
  const fs = data.final_signal
  const p = fs.probability
  return (
    <div className="final" data-testid="final-signal">
      <p className="muted small-text">Final signal</p>
      {fs.direction ? (
        <p className={`direction big ${fs.direction.toLowerCase()}`}>{fs.direction}</p>
      ) : (
        <p className="direction big none">NO SIGNAL</p>
      )}
      <p className="muted small-text">
        {data.asset.canonical_symbol ? displaySymbol(data.asset.canonical_symbol) : `active ${data.asset.active_id}`} · expiration{' '}
        {data.expiration} · timeframe {data.timeframe}
      </p>
      {/* Only a lower 95% confidence bound may be shown; any other value is withheld. */}
      <p data-testid="probability">
        {p.value !== null && p.statistic === 'lower_95_bound'
          ? `Lower 95% bound: ${(p.value * 100).toFixed(1)}%`
          : 'Probability: not validated'}
      </p>
      <p className="reason">{p.reason}</p>
      {/* Every gate is shown with its result, so the reader sees which one blocks a direction. */}
      <ol className="gates small-text" data-testid="gates">
        {fs.gates.map((g) => (
          <li key={g.name} data-testid={`gate-${g.name}`}>
            {g.passed ? 'Pass' : 'Blocked'} · {g.name.replace(/_/g, ' ')}: {g.detail}
          </li>
        ))}
      </ol>
    </div>
  )
}

export function SignalPanel({ data }: { data: Dashboard }) {
  const c = data.consensus
  return (
    <Panel title="Overall signal strength" className="signal-panel">
      <Gauge consensus={c} />
      <p className="center small-text" data-testid="consensus">
        Groups: {c.buy} buy · {c.sell} sell · {c.neutral} neutral (of {c.total_groups} groups). Strategies: {c.available} of {c.total} available.
        Direction needs {c.threshold} independent groups agreeing (engulfing counts once). State: {c.state}{c.direction ? ` (${c.direction})` : ''}.
      </p>
      <CadenceLine cadence={data.cadence} />
      <FinalSignal data={data} />
    </Panel>
  )
}

function CadenceLine({ cadence }: { cadence?: Cadence }) {
  if (!cadence) return null
  if (cadence.last_emitted_at === null || cadence.last_tier === 'START') {
    return (
      <p className="center small-text" data-testid="cadence">
        No signal emitted yet. {cadence.last_emitted_at ? `The timer started at ${cadence.last_emitted_at}. ` : ''}
        Next advisory due by {cadence.next_due_at ?? 'the first live observation'}.
      </p>
    )
  }
  return (
    <p className="center small-text" data-testid="cadence">
      Last emitted {cadence.last_emitted_at} ({cadence.last_tier}). Next advisory due by {cadence.next_due_at}.
    </p>
  )
}
