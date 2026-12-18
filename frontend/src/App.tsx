import { useEffect, useState } from 'react'
import { fetchDashboard, fetchPerformance, type Dashboard, type Expiration, type Performance,
  type Timeframe } from './api/dashboard'
import { fetchInstruments, type Instrument } from './api/instruments'
import { Header } from './dashboard/Header'
import { StrategyGrid } from './dashboard/StrategyGrid'
import { ConsensusCard, FinalSignalCard } from './dashboard/Summary'
import { Filters } from './dashboard/Filters'
import { MlPanel, OpportunitiesPanel, PerformancePanel, TechnicalPanel } from './dashboard/Analysis'

const DEFAULT_ASSET = 1861
const REFRESH_MS = 5000

interface Selection { asset: number; timeframe: Timeframe; expiration: Expiration }

// Signal generation only. Every value shown comes from the platform's stored evidence.
export default function App() {
  const [sel, setSel] = useState<Selection>({ asset: DEFAULT_ASSET, timeframe: 'M1', expiration: '3m' })
  const [assets, setAssets] = useState<Instrument[]>([])
  const [dash, setDash] = useState<Dashboard | null>(null)
  const [perf, setPerf] = useState<Performance | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const c = new AbortController()
    fetchInstruments(c.signal)
      .then((list) => setAssets(list.filter((i) => i.enabled === 1 && i.is_suspended === 0)))
      .catch((e: unknown) => { if (!c.signal.aborted) setError(String(e)) })
    return () => c.abort()
  }, [])

  useEffect(() => {
    let cancelled = false
    const load = () => {
      const c = new AbortController()
      fetchDashboard(sel, c.signal)
        .then((d) => { if (!cancelled) { setDash(d); setError(null) } })
        .catch((e: unknown) => {
          if (cancelled || c.signal.aborted) return
          // A failed poll must not leave the previous numbers on screen under an error.
          setDash(null)
          setError(String(e))
        })
      fetchPerformance({ asset: sel.asset, expiration: sel.expiration }, c.signal)
        .then((p) => { if (!cancelled) setPerf(p) })
        .catch(() => { if (!cancelled && !c.signal.aborted) setPerf(null) })
      return c
    }
    let active = load()
    const timer = window.setInterval(() => { active.abort(); active = load() }, REFRESH_MS)
    return () => { cancelled = true; window.clearInterval(timer); active.abort() }
  }, [sel])

  return (
    <main className="shell">
      {dash ? <Header data={dash} /> : <h1>IQ Option AI Trading Intelligence</h1>}
      {error && <p role="alert" className="banner" data-testid="app-error">Cannot load dashboard: {error}</p>}
      <Filters
        assets={assets}
        asset={sel.asset}
        timeframe={sel.timeframe}
        expiration={sel.expiration}
        onAsset={(asset) => setSel((s) => ({ ...s, asset }))}
        onTimeframe={(timeframe) => setSel((s) => ({ ...s, timeframe }))}
        onExpiration={(expiration) => setSel((s) => ({ ...s, expiration }))}
      />
      {!dash && !error && <p className="muted">Loading dashboard...</p>}
      {dash && (
        <>
          <OpportunitiesPanel data={dash} />
          <StrategyGrid strategies={dash.strategies} />
          <div className="summary-row">
            <ConsensusCard data={dash} />
            <FinalSignalCard data={dash} />
          </div>
          <section className="analysis" aria-label="Analysis panels">
            <details open><summary>Technical analysis (S1–S3)</summary><TechnicalPanel data={dash} /></details>
            <details><summary>ML analysis (6 models)</summary><MlPanel /></details>
            <details open><summary>Performance and history</summary><PerformancePanel perf={perf} /></details>
          </section>
        </>
      )}
    </main>
  )
}
