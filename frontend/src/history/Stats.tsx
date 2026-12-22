import type { HistorySummary } from '../api/history'
import { interval95, NO_VALUE, usd } from '../lib/format'
import { Stat } from '../ui/parts'

interface Props {
  summary: HistorySummary
  unavailable: Record<string, string>
  maxExposure: number
  paperPnl: number | null
}

// Every figure is either supplied by the log or shown as "—" with the reason it is missing.
// The win rate is withheld until the sample floor is met, and always shown with n.
export function StatRow({ summary: s, unavailable, maxExposure, paperPnl }: Props) {
  return (
    <div className="stats" role="group" aria-label="Summary">
      <Stat label="Signals" testId="stat-signals" value={s.signals}
        note={s.signals === 0 ? 'none logged' : `${s.decided} decided · ${s.pending} pending`} />
      <Stat label="Win rate" testId="stat-winrate"
        value={s.validated && s.win_rate !== null ? `${(s.win_rate * 100).toFixed(1)}%` : NO_VALUE}
        note={s.validated
          ? `95% ${interval95(s.interval)} · n ${s.decided}`
          : `not validated: ${s.decided} of ${s.min_decided} decided`} />
      {paperPnl === null
        ? <Stat label="Paper P&L" value={NO_VALUE} note={unavailable.paper_pnl ?? 'not available'} />
        : <Stat label="Paper P&L" testId="stat-paper-pnl" value={usd(paperPnl)}
            note="simulated, assumed payout" />}
      <Stat label="Profit factor" value={NO_VALUE} note={unavailable.profit_factor ?? 'not available'} />
      <Stat label="Max drawdown" value={NO_VALUE} note={unavailable.max_drawdown ?? 'not available'} />
      <Stat label="Max ladder exposure" tone="warn" testId="stat-exposure" value={usd(maxExposure, 0)}
        note="plan, not a result" />
    </div>
  )
}
