import type { StrategyCard, StrategyStatus } from '../api/dashboard'
import type { Emitted, SlotState } from '../api/emitted'
import { Panel } from '../ui/parts'

const EMITTER_LABEL: Record<SlotState, string> = {
  IN_EMITTER: 'In emitter',
  PROPOSED_ONLY: 'Legacy variant, not live',
  BLOCKED: 'Not in emitter',
  NOT_EVALUATED: 'Not evaluated',
}
const EMITTER_TONE: Record<SlotState, string> = {
  IN_EMITTER: 'good', PROPOSED_ONLY: 'warn', BLOCKED: 'bad', NOT_EVALUATED: 'muted',
}
const LIVE_LABEL: Record<StrategyStatus, string> = {
  AVAILABLE: 'Live', INSUFFICIENT_DATA: 'Live: insufficient data', NOT_IMPLEMENTED: 'Live: not implemented',
}
const DIRECTION_CLASS: Record<string, string> = { BUY: 'buy', SELL: 'sell', NEUTRAL: 'neutral' }

// One card per strategy slot. The top line is what the emitter evaluated (from its output file);
// the bottom line is what this page's live evaluation produced for the selected asset. Neither
// shows a win rate: no per-strategy rate has passed validation.
export function SlotGrid({ strategies, emitted }: { strategies: StrategyCard[]; emitted: Emitted | null }) {
  const slots = emitted?.available ? emitted.slots : null
  return (
    <Panel title="Strategy status"
      aside={emitted?.available ? 'from the emitter output · no win rates shown here'
        : 'emitter output unavailable'}
      className="slots-panel">
      <div className="slot-grid" aria-label="Strategies">
        {strategies.map((s, i) => {
          const slot = slots?.find((x) => x.strategy_id === s.strategy_id)
          return (
            <article key={s.strategy_id} className="slot" data-testid={`card-${s.strategy_id}`}>
              <span className="muted small-text">Slot {i + 1}</span>
              <h3>Strategy {i + 1}</h3>
              <p className="muted small-text">{s.name}</p>
              {slot && (
                <p className={`slot-state ${EMITTER_TONE[slot.state]}`}>
                  {EMITTER_LABEL[slot.state]}
                </p>
              )}
              {slot?.reason && <p className="reason">{slot.reason}</p>}
              <p className="live-line">
                {s.status === 'AVAILABLE' && s.direction
                  ? <>{LIVE_LABEL.AVAILABLE}: <b className={`direction ${DIRECTION_CLASS[s.direction]}`}>{s.direction}</b></>
                  : LIVE_LABEL[s.status]}
              </p>
              {s.status !== 'NOT_IMPLEMENTED' && s.reason && <p className="reason">{s.reason}</p>}
            </article>
          )
        })}
      </div>
    </Panel>
  )
}
