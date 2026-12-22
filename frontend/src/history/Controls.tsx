import { clampLevels, MAX_LEVELS, MIN_LEVELS, MULTIPLIERS, type Multiplier } from '../lib/ladder'
import { Chip, Panel } from '../ui/parts'

export function AccountPanel() {
  return (
    <Panel title="Account" id="account">
      <div className="segmented" role="group" aria-label="Account type">
        <button type="button" className="chip active" aria-pressed="true">Paper</button>
        <button type="button" className="chip" aria-pressed="false" disabled
          title="Live trading is disabled: this system generates signals only.">Live · locked</button>
      </div>
      <p className="muted small-text">Live trading is disabled: this system generates signals only.</p>
    </Panel>
  )
}

// The paper trader runs as its own process (scripts/dev.ps1 -Paper). The API is read-only by
// design, so this page cannot start or stop it: the switch only shows that it is off here.
export function AutomationPanel() {
  return (
    <Panel title="Automation" id="automation">
      <label className="switch" title="Set by the paper trader process, not by this page.">
        <input type="checkbox" role="switch" checked={false} disabled readOnly
          aria-label="Auto-trade signals" />
        <span className="track" aria-hidden="true" />
        <span>Auto-trade signals: off</span>
      </label>
      <p className="muted small-text">
        Paper trades only. Start them with scripts\dev.ps1 -Paper. Nothing is sent to a broker.
      </p>
    </Panel>
  )
}

interface MartingaleProps {
  levels: number
  multiplier: Multiplier
  base: number
  onLevels: (n: number) => void
  onMultiplier: (m: Multiplier) => void
  onBase: (n: number) => void
}

export function MartingalePanel(p: MartingaleProps) {
  return (
    <Panel title="Martingale" id="money-management">
      <div className="martingale">
        <div className="stepper" role="group" aria-label="Ladder levels">
          <button type="button" className="btn small" aria-label="Fewer levels"
            disabled={p.levels <= MIN_LEVELS} onClick={() => p.onLevels(clampLevels(p.levels - 1))}>−</button>
          <output aria-live="polite">{p.levels} lvl</output>
          <button type="button" className="btn small" aria-label="More levels"
            disabled={p.levels >= MAX_LEVELS} onClick={() => p.onLevels(clampLevels(p.levels + 1))}>+</button>
        </div>
        <div className="chips" role="group" aria-label="Multiplier">
          {MULTIPLIERS.map((m) => (
            <Chip key={m} active={m === p.multiplier} onClick={() => p.onMultiplier(m)}>{m}×</Chip>
          ))}
        </div>
        <label className="base">
          <span className="muted small-text">Base $</span>
          <input type="number" min={1} step={1} value={p.base} aria-label="Base stake"
            onChange={(e) => { const n = Number(e.target.value); if (Number.isFinite(n) && n > 0) p.onBase(n) }} />
        </label>
      </div>
      <p className="warn small-text">Doubling stakes after losses can lose the whole ladder.</p>
    </Panel>
  )
}
