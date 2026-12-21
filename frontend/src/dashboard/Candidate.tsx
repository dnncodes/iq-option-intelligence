import type { Emitted, EmittedSignal, RateBlock } from '../api/emitted'
import { displaySymbol } from '../lib/symbol'
import { interval95, minutesAgo, pct, utcDateTime } from '../lib/format'
import { Panel } from '../ui/parts'

function Rate({ block }: { block: RateBlock | null }) {
  if (!block) return <>not reported</>
  return (
    <>
      <b>{pct(block.rate)}</b> · n {block.decided.toLocaleString('en-US')}
      <span className="block muted small-text">95% interval {interval95(block.interval)}</span>
    </>
  )
}

function Facts({ s }: { s: EmittedSignal }) {
  return (
    <dl className="facts">
      <dt>Training rate</dt><dd><Rate block={s.training} /></dd>
      <dt>Held-out rate</dt><dd><Rate block={s.held_out} /></dd>
      <dt>Pass mark (Holm)</dt>
      <dd className={s.passes_pass_mark ? 'good' : 'bad'}>
        {s.passes_pass_mark ? 'Met' : 'Not met'}
        {s.holm_adjusted_p !== null && <span className="muted small-text"> · adj. p {s.holm_adjusted_p}</span>}
      </dd>
      <dt>Candle age</dt>
      <dd className={s.stale ? 'warn' : ''}>
        {minutesAgo(s.decision_candle_age_minutes)}{s.stale ? ' · stale' : ''}
      </dd>
      <dt>Expected value</dt><dd>{s.ev_per_unit === null ? 'Not computed' : s.ev_per_unit.toFixed(3)}</dd>
    </dl>
  )
}

// The best-ranked candidate the emitter produced, with the evidence next to it and every reason
// it is or is not actionable. The direction is shown, but never as a call to act.
export function CandidatePanel({ emitted }: { emitted: Emitted | null }) {
  const body = () => {
    if (emitted === null) return <p className="muted">Loading emitter output...</p>
    if (!emitted.available) return <p className="muted" data-testid="emitted-unavailable">{emitted.reason}</p>
    const s = emitted.signal
    if (!s) {
      return <p data-testid="no-candidate">No candidate: no strategy family qualified in the last emitter run.</p>
    }
    return (
      <div className="candidate">
        <div className="candidate-head">
          <p className="muted small-text">Last emitted candidate · {s.expiry_minutes ?? '?'} min</p>
          <p className={`direction big ${s.direction?.toLowerCase() ?? 'none'}`}>{s.direction ?? 'NONE'}</p>
          <p className="muted small-text">
            {s.family ?? 'unknown family'} · {s.symbol ? displaySymbol(s.symbol) : `asset ${s.instrument_id ?? '?'}`}
          </p>
          <p className="muted small-text">
            Decision candle {utcDateTime(s.decision_candle_open)}
          </p>
        </div>
        <Facts s={s} />
        <div className="why">
          <h3>{s.actionable ? 'Conditions' : 'Why this is not a signal to act on'}</h3>
          <ul>
            {s.reasons.length === 0
              ? <li>No blocking reason recorded.</li>
              : s.reasons.map((r) => <li key={r}>{r}</li>)}
          </ul>
        </div>
      </div>
    )
  }
  return <Panel title="Emitter candidate" className="candidate-panel" testId="candidate">{body()}</Panel>
}

export function RiskPanel() {
  return (
    <Panel title="Risk warnings" className="risk-panel">
      <ul>
        <li>Market volatility can rise quickly.</li>
        <li>Avoid trading around major news.</li>
        <li>Past sample results do not predict live outcomes.</li>
      </ul>
    </Panel>
  )
}
