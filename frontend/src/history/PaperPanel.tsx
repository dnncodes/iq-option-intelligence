import type { PaperReport, PaperSummary, PaperTrade } from '../api/paper'
import { interval95, NO_VALUE, usd, utcDateTime } from '../lib/format'
import { Panel, Stat } from '../ui/parts'

interface Props {
  report: PaperReport | null
  error: string | null
}

// A paper account is simulated: it records what the emitter's signals would have done at the
// assumed payout. Its win rate is withheld until the sample floor is met, like every other rate.
export function PaperPanel({ report, error }: Props) {
  if (error) {
    return (
      <Panel title="Paper trading" id="paper-trading">
        <p role="alert" className="banner" data-testid="paper-error">Cannot load paper account: {error}</p>
      </Panel>
    )
  }
  if (!report) return <Panel title="Paper trading" id="paper-trading"><p className="muted">Loading…</p></Panel>
  if (!report.available) {
    return (
      <Panel title="Paper trading" id="paper-trading">
        <p className="muted" data-testid="paper-unavailable">{report.reason}</p>
      </Panel>
    )
  }
  const a = report.account
  return (
    <Panel title="Paper trading" id="paper-trading">
      <div className="stats" role="group" aria-label="Paper account">
        <Stat label="Paper balance" testId="paper-balance" value={usd(a.balance)}
          note={`started ${usd(a.starting_balance)} · ${a.currency}`} />
        <Stat label="Paper P&L" testId="paper-pnl" value={usd(report.overall.pnl)}
          note={`payout ${Math.round(a.payout_assumed * 100)}% (assumed, not verified)`} />
        <Stat label="Win rate" testId="paper-winrate" value={winRate(report.overall)}
          note={rateNote(report.overall)} />
        <Stat label="Open" testId="paper-open" value={report.overall.open}
          note={report.overall.open ? 'one trade at a time' : 'no open trade'} />
      </div>
      <div className="paper-split">
        <Split title="On a pass-mark signal" summary={report.pass_mark} />
        <Split title="On other signals (not passing the pass mark)" summary={report.not_pass_mark} />
      </div>
      <PaperTrades trades={report.trades} />
      <p className="footnote">{report.note} {a.payout_note}</p>
    </Panel>
  )
}

function winRate(s: PaperSummary): string {
  return s.validated && s.win_rate !== null ? `${(s.win_rate * 100).toFixed(1)}%` : NO_VALUE
}

function rateNote(s: PaperSummary): string {
  if (s.validated) return `95% ${interval95(s.interval)} · n ${s.decided}`
  return `not validated: ${s.decided} decided, 200 needed`
}

function Split({ title, summary }: { title: string; summary: PaperSummary }) {
  return (
    <div className="paper-split-cell">
      <h3 className="small-text">{title}</h3>
      <p className="muted small-text">
        {summary.settled === 0 ? 'no settled trades yet'
          : `${summary.wins} wins · ${summary.losses} losses · ${summary.decided} decided`}
        {summary.settled > 0 && ` · P&L ${usd(summary.pnl)} · win rate ${winRate(summary)}`}
      </p>
    </div>
  )
}

function PaperTrades({ trades }: { trades: PaperTrade[] }) {
  if (trades.length === 0) {
    return <p className="muted" data-testid="paper-empty">No paper trades yet.</p>
  }
  return (
    <table className="table" data-testid="paper-trades">
      <thead>
        <tr><th>Opened (UTC)</th><th>Family</th><th>Dir</th><th>Pass mark</th>
          <th>Stake</th><th>Entry</th><th>Result</th><th>P&amp;L</th></tr>
      </thead>
      <tbody>
        {trades.map((t) => (
          <tr key={`${t.opened_at}-${t.family}-${t.entry_price}`}>
            <td>{utcDateTime(t.opened_at)}</td>
            <td>{t.family}{t.proposed ? ' (proposed)' : ''}</td>
            <td>{t.direction}</td>
            <td>{t.passes_pass_mark ? 'yes' : 'no'}</td>
            <td>{usd(t.stake)}</td>
            <td>{t.entry_price.toFixed(5)}</td>
            <td>{t.status === 'OPEN' ? 'open' : (t.outcome ?? NO_VALUE)}</td>
            <td>{t.pnl === null ? NO_VALUE : usd(t.pnl)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
