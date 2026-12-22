import { useMemo, useState } from 'react'
import { fetchEmitted } from '../api/emitted'
import { fetchHistory } from '../api/history'
import { fetchPaper } from '../api/paper'
import { AccountPanel, AutomationPanel, MartingalePanel } from '../history/Controls'
import { BalancePanel, LadderPanel, StrategyStatusPanel } from '../history/Panels'
import { StatRow } from '../history/Stats'
import { PaperPanel } from '../history/PaperPanel'
import { HistoryTable } from '../history/Table'
import { utcDateTime } from '../lib/format'
import { buildLadder, DEFAULT_BASE_STAKE, maxExposure, type Multiplier } from '../lib/ladder'
import { usePoll } from '../lib/usePoll'
import { FeedBadge } from '../ui/parts'
import { Shell } from '../ui/Shell'

const ASSET = 1861
const PAGE_SIZE = 50
const REFRESH_MS = 10000
const EMITTER_REFRESH_MS = 30000

const TABS: [string, string][] = [
  ['signal-history', 'Signal history'],
  ['performance', 'Performance'],
  ['money-management', 'Money management'],
  ['paper-trading', 'Paper trading'],
  ['automation', 'Automation'],
]

export default function HistoryPage() {
  const [offset, setOffset] = useState(0)
  const [levels, setLevels] = useState(5)
  const [multiplier, setMultiplier] = useState<Multiplier>(2.5)
  const [base, setBase] = useState(DEFAULT_BASE_STAKE)

  const history = usePoll((s) => fetchHistory({ asset: ASSET, limit: PAGE_SIZE, offset }, s),
    `history|${offset}`, REFRESH_MS)
  const emitted = usePoll(fetchEmitted, 'emitted', EMITTER_REFRESH_MS)
  const paper = usePoll(fetchPaper, 'paper', REFRESH_MS)
  const p = paper.data?.available ? paper.data : null
  const rows = useMemo(() => buildLadder(base, multiplier, levels), [base, multiplier, levels])

  const h = history.data
  const status = h && (
    <>
      <FeedBadge state={h.feed.state} ageSeconds={h.feed.age_seconds} />
      <span className="muted small-text">
        {h.total === 0 ? 'no signals logged' : `${h.total} signals logged`}
      </span>
    </>
  )
  const tabs = (
    <nav aria-label="Sections" className="tabs">
      {TABS.map(([id, label]) => <a key={id} href={`#/history`} onClick={(e) => {
        e.preventDefault()
        document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }} className="tab">{label}</a>)}
    </nav>
  )

  return (
    <Shell route="history" title="Signal history" subtitle="Signals emitted and how they resolved"
      status={status} tabs={tabs}>
      {history.error && (
        <p role="alert" className="banner" data-testid="app-error">Cannot load history: {history.error}</p>
      )}
      {!h && !history.error && <p className="muted">Loading history...</p>}
      <div className="row three">
        <AccountPanel />
        <AutomationPanel />
        <MartingalePanel levels={levels} multiplier={multiplier} base={base}
          onLevels={setLevels} onMultiplier={setMultiplier} onBase={setBase} />
      </div>
      {h && <StatRow summary={h.summary} unavailable={h.unavailable} maxExposure={maxExposure(rows)}
        paperPnl={p ? p.overall.pnl : null} />}
      <div className="row three">
        <BalancePanel reason={p
          ? 'Paper balance is in the Paper trading section below.'
          : (h?.unavailable.paper_balance ?? 'No balance history.')} />
        <StrategyStatusPanel emitted={emitted.data ?? (emitted.error
          ? { available: false, reason: emitted.error } : null)} />
        <LadderPanel rows={rows} base={base} multiplier={multiplier} />
      </div>
      <PaperPanel report={paper.data} error={paper.error} />
      {h && <HistoryTable history={h} onPage={setOffset} />}
      <footer className="strip" aria-label="Status">
        <span>Market data: <b>{h ? ({ LIVE: 'live', STALE: 'stale', NO_DATA: 'not connected' } as const)[h.feed.state] : '…'}</b></span>
        <span>Strategy status: <b>{emitted.data?.available ? `from the emitter · ${utcDateTime(emitted.data.generated_at)}` : 'unavailable'}</b></span>
        <span>Signals logged: <b>{h?.total ?? '…'}</b></span>
        <span>Paper trades: <b>{p ? `${p.overall.settled} settled, ${p.overall.open} open` : 'none'}</b></span>
        <span>Live orders: <b className="bad">none (by design)</b></span>
      </footer>
      <p className="footnote">
        No results are shown unless the log holds them. The ladder is a plan. Paper P&amp;L is simulated at an
        assumed payout and is not a broker figure. No real money or broker orders are involved.
      </p>
    </Shell>
  )
}
