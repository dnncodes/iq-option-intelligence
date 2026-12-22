import type { History, HistoryEntry } from '../api/history'
import { entriesToCsv } from '../lib/csv'
import { expiryLabel, NO_VALUE, utcDateTime } from '../lib/format'
import { displaySymbol } from '../lib/symbol'
import { Chip } from '../ui/parts'

const RESULT_TONE: Record<HistoryEntry['outcome'], string> = {
  WIN: 'good', LOSS: 'bad', TIE: 'muted', UNRESOLVED: 'muted', PENDING: 'warn',
}

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

interface Props {
  history: History
  onPage: (offset: number) => void
}

// Columns the log does not record (payout, level, stake, P&L, balance) are kept in place and
// shown as "—", so the layout is stable and a reader can see exactly what is missing.
export function HistoryTable({ history: h, onPage }: Props) {
  const first = h.total === 0 ? 0 : h.offset + 1
  const last = h.offset + h.entries.length
  return (
    <section id="signal-history" className="panel" aria-labelledby="signal-history-title">
      <div className="panel-head">
        <h2 id="signal-history-title">Signal log</h2>
        <div className="chips">
          <Chip active>All</Chip>
          {['Forex', 'Crypto', 'Stocks'].map((m) => (
            <Chip key={m} disabled title="Category not verified: the provider does not assign FX/OTC">{m}</Chip>
          ))}
          <button type="button" className="btn small" disabled={h.entries.length === 0}
            onClick={() => download('signal-history.csv', entriesToCsv(h.entries))}>
            Export CSV{h.entries.length === 0 ? ' (no rows)' : ''}
          </button>
        </div>
      </div>
      <div className="table-wrap">
        <table className="data wide" data-testid="history-table">
          <thead>
            <tr>
              <th scope="col">#</th><th scope="col">Time</th><th scope="col">Asset</th>
              <th scope="col">Dir</th><th scope="col">Strategy</th><th scope="col">Exp</th>
              <th scope="col" className="num">Payout</th><th scope="col" className="num">Lvl</th>
              <th scope="col" className="num">Stake</th><th scope="col">Result</th>
              <th scope="col" className="num">P&amp;L</th><th scope="col" className="num">Balance</th>
              <th scope="col">Mode</th>
            </tr>
          </thead>
          <tbody>
            {h.entries.length === 0 && (
              <tr><td colSpan={13} className="empty" data-testid="history-empty">
                No signals logged yet. A signal appears here once the notifier posts one, and its
                result is added when the expiry is labelled.
              </td></tr>
            )}
            {h.entries.map((e, i) => (
              <tr key={e.key}>
                <td>{h.total - h.offset - i}</td>
                <td>{utcDateTime(e.time)}</td>
                <td>{displaySymbol(e.symbol)}</td>
                <td className={e.direction === 'BUY' ? 'buy' : 'sell'}>{e.direction}</td>
                <td>{e.strategy_id.replace('_', ' ')}</td>
                <td>{expiryLabel(e.expiry_seconds)}</td>
                {[0, 1, 2].map((k) => <td key={k} className="num muted" title="Not recorded">{NO_VALUE}</td>)}
                <td className={RESULT_TONE[e.outcome]}>{e.outcome.charAt(0) + e.outcome.slice(1).toLowerCase()}</td>
                {[0, 1].map((k) => <td key={k} className="num muted" title="Not recorded">{NO_VALUE}</td>)}
                <td><span className="tag">Logged</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="pager">
        <span className="muted small-text">Showing {first}–{last} of {h.total}</span>
        <span className="chips">
          <button type="button" className="btn small" disabled={h.offset === 0}
            onClick={() => onPage(Math.max(0, h.offset - h.limit))}>Newer</button>
          <button type="button" className="btn small" disabled={last >= h.total}
            onClick={() => onPage(h.offset + h.limit)}>Older</button>
        </span>
      </div>
    </section>
  )
}
