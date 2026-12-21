import type { Emitted, SlotState } from '../api/emitted'
import { usd } from '../lib/format'
import type { LadderRow } from '../lib/ladder'
import { Panel } from '../ui/parts'

const STATE_LABEL: Record<SlotState, [string, string]> = {
  IN_EMITTER: ['In emitter', 'good'],
  PROPOSED_ONLY: ['Proposed only', 'warn'],
  BLOCKED: ['Blocked in source', 'bad'],
  NOT_EVALUATED: ['Not evaluated', 'muted'],
}

export function BalancePanel({ reason }: { reason: string }) {
  return (
    <Panel title="Paper balance" aside="no paper trades yet" id="paper-trading" className="balance-panel">
      <div className="empty-chart" data-testid="balance-empty">{reason}</div>
    </Panel>
  )
}

export function StrategyStatusPanel({ emitted }: { emitted: Emitted | null }) {
  return (
    <Panel title="Strategy status" id="performance">
      {emitted === null && <p className="muted">Loading...</p>}
      {emitted && !emitted.available && <p className="muted">{emitted.reason}</p>}
      {emitted?.available && (
        <ul className="status-list">
          {emitted.slots.map((s, i) => {
            const [label, tone] = STATE_LABEL[s.state]
            return (
              <li key={s.strategy_id}>
                <span>Strategy {i + 1}</span>
                <span className={tone} title={s.reason ?? undefined}>{label}</span>
              </li>
            )
          })}
        </ul>
      )}
      <p className="muted small-text">From the emitter output. No win rates shown.</p>
    </Panel>
  )
}

export function LadderPanel({ rows, base, multiplier }: {
  rows: readonly LadderRow[]
  base: number
  multiplier: number
}) {
  return (
    <Panel title={`Ladder · base ${usd(base, 0)}, ×${multiplier}`} aside="plan" className="ladder-panel">
      <table className="data" data-testid="ladder">
        <caption className="sr-only">Stake at each martingale level and the total at risk</caption>
        <thead>
          <tr><th scope="col">Lvl</th><th scope="col" className="num">Stake</th>
            <th scope="col" className="num">Total at risk</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.level}>
              <td>{r.level}</td><td className="num">{usd(r.stake)}</td><td className="num">{usd(r.cumulative)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  )
}
