import { useEffect, useState } from 'react'
import { fetchDashboard, fetchPerformance, type Expiration, type Timeframe } from '../api/dashboard'
import { fetchEmitted } from '../api/emitted'
import { fetchInstruments, type Instrument } from '../api/instruments'
import { usePoll } from '../lib/usePoll'
import { utcDateTime } from '../lib/format'
import { CandidatePanel, RiskPanel } from '../dashboard/Candidate'
import { EvidencePanel } from '../dashboard/Evidence'
import { QuickStatus } from '../dashboard/QuickStatus'
import { Watchlist } from '../dashboard/Watchlist'
import { Filters } from '../dashboard/Filters'
import { SignalPanel } from '../dashboard/Signal'
import { SlotGrid } from '../dashboard/SlotGrid'
import { FeedBadge } from '../ui/parts'
import { Shell } from '../ui/Shell'

const DEFAULT_ASSET = 1861
const REFRESH_MS = 5000
const EMITTER_REFRESH_MS = 30000
const CLOCK_SKEW_WARN_SECONDS = 30

export default function DashboardPage() {
  const [asset, setAsset] = useState(DEFAULT_ASSET)
  const [timeframe, setTimeframe] = useState<Timeframe>('M1')
  const [expiration, setExpiration] = useState<Expiration>('3m')
  const [query, setQuery] = useState('')
  const [assets, setAssets] = useState<Instrument[]>([])
  const [listError, setListError] = useState<string | null>(null)

  useEffect(() => {
    const c = new AbortController()
    fetchInstruments(c.signal)
      .then(setAssets)
      .catch((e: unknown) => { if (!c.signal.aborted) setListError(String(e)) })
    return () => c.abort()
  }, [])

  const key = `${asset}|${timeframe}|${expiration}`
  const dash = usePoll((s) => fetchDashboard({ asset, timeframe, expiration }, s), key, REFRESH_MS)
  const perf = usePoll((s) => fetchPerformance({ asset, expiration }, s), `${asset}|${expiration}`, REFRESH_MS)
  const emitted = usePoll(fetchEmitted, 'emitted', EMITTER_REFRESH_MS)

  const error = dash.error ?? listError
  const generated = emitted.data?.available ? emitted.data.generated_at : null
  const status = dash.data && (
    <>
      <FeedBadge state={dash.data.feed.state} ageSeconds={dash.data.feed.age_seconds} />
      <span className="muted small-text">
        {generated ? `Emitter run ${utcDateTime(generated)}` : 'No emitter run'}
      </span>
    </>
  )

  return (
    <Shell route="dashboard" title="AI Trading Intelligence"
      subtitle="Signal analysis only · no orders are placed" status={status}>
      {error && (
        <p role="alert" className="banner" data-testid="app-error">Cannot load dashboard: {error}</p>
      )}
      {dash.data?.feed.state === 'STALE' && (
        <p role="alert" className="banner" data-testid="stale-banner">
          The last bar is {dash.data.feed.age_seconds}s old (limit {dash.data.feed.stale_after_seconds}s).
          The recorder may be stopped. Signals below use the stored data only and may be out of date.
        </p>
      )}
      {(dash.data?.feed.clock_skew_seconds ?? 0) > CLOCK_SKEW_WARN_SECONDS && (
        <p role="alert" className="banner" data-testid="clock-banner">
          This computer's clock is about {Math.round((dash.data?.feed.clock_skew_seconds ?? 0) / 60)} min
          behind the data feed. Ages and expiry times on this page may be wrong. Sync the system clock.
        </p>
      )}
      {!dash.data && !error && <p className="muted">Loading dashboard...</p>}
      <Filters assets={assets} asset={asset} query={query} timeframe={timeframe}
        expiration={expiration} onAsset={setAsset} onQuery={setQuery}
        onTimeframe={setTimeframe} onExpiration={setExpiration}
        classification={dash.data?.asset.classification ?? null}
        payout={dash.data?.payout ?? null} />
      {dash.data && (
        <>
          <SignalPanel data={dash.data} />
          <SlotGrid strategies={dash.data.strategies} emitted={emitted.data} />
          <div className="row two-one">
            <CandidatePanel emitted={emitted.error ? { available: false, reason: emitted.error } : emitted.data} />
            <div className="stack">
              <EvidencePanel perf={perf.data} />
              <RiskPanel />
            </div>
          </div>
        </>
      )}
      {dash.data && (
        <Watchlist data={dash.data} assets={assets} expiration={expiration} selected={asset}
          onSelect={setAsset} />
      )}
      {dash.data && <QuickStatus feed={dash.data.feed.state} />}
      <p className="footnote">
        Signal figures come from docs/signals/latest-signal.json and the stored market data.
        No order can be placed from this page.
      </p>
    </Shell>
  )
}
