import { useEffect, useState } from 'react'
import { fetchHealth, type HealthStatus } from './api/health'
import { fetchInstruments, summarise, type FeedSummary, type Instrument } from './api/instruments'

type LoadState<T> =
  | { kind: 'loading' }
  | { kind: 'ok'; data: T }
  | { kind: 'error'; message: string }

const PREVIEW_ROWS = 50

function useLoad<T>(load: (signal: AbortSignal) => Promise<T>): LoadState<T> {
  const [state, setState] = useState<LoadState<T>>({ kind: 'loading' })
  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
      .then((data) => setState({ kind: 'ok', data }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) return
        setState({ kind: 'error', message: err instanceof Error ? err.message : 'Unknown error' })
      })
    return () => controller.abort()
    // load is a module-level function in every use; it never changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return state
}

function FeedPanel({ summary, rows }: { summary: FeedSummary; rows: Instrument[] }) {
  return (
    <>
      <dl className="counts" data-testid="feed-summary">
        <div><dt>Symbols</dt><dd>{summary.total}</dd></div>
        <div><dt>Available</dt><dd>{summary.available}</dd></div>
        <div><dt>Scanned</dt><dd>{summary.scanned}</dd></div>
        <div><dt>Moving</dt><dd>{summary.moving}</dd></div>
        <div><dt>Flat</dt><dd>{summary.flat}</dd></div>
        <div><dt>Silent</dt><dd>{summary.silent}</dd></div>
        <div><dt>Error</dt><dd>{summary.error}</dd></div>
      </dl>
      <table>
        <thead>
          <tr>
            <th>Symbol</th><th>Section</th><th>Available</th><th>Scan</th>
            <th>Frames</th><th>Distinct prices</th>
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, PREVIEW_ROWS).map((r) => (
            <tr key={r.instrument_id}>
              <td>{r.canonical_symbol}</td>
              <td>{r.section ?? '-'}</td>
              <td>{r.enabled === 1 && r.is_suspended === 0 ? 'yes' : 'no'}</td>
              <td>{r.last_status ?? 'not scanned'}</td>
              <td>{r.last_frames ?? '-'}</td>
              <td>{r.last_distinct_closes ?? '-'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">
        Showing {Math.min(PREVIEW_ROWS, rows.length)} of {rows.length}. Category is UNVERIFIED for
        every symbol: no provider classification is available yet.
      </p>
    </>
  )
}

// Signal generation only. No order execution.
export default function App() {
  const health = useLoad<HealthStatus>(fetchHealth)
  const feed = useLoad<Instrument[]>(fetchInstruments)

  return (
    <main className="shell">
      <header>
        <h1>IQ Option AI Trading Intelligence</h1>
        <p className="tagline">Signal generation only. No order execution.</p>
      </header>

      <section className="panel" aria-label="Backend status">
        <h2>Backend status</h2>
        {health.kind === 'loading' && <p>Checking backend...</p>}
        {health.kind === 'ok' && (
          <p data-testid="backend-status">
            Backend {health.data.status} (version {health.data.version})
          </p>
        )}
        {health.kind === 'error' && (
          <p role="alert" data-testid="backend-error">
            Backend unreachable: {health.message}
          </p>
        )}
      </section>

      <section className="panel" aria-label="Data feed">
        <h2>Market catalogue and scan</h2>
        {feed.kind === 'loading' && <p>Loading catalogue...</p>}
        {feed.kind === 'error' && (
          <p role="alert" data-testid="feed-error">Catalogue unavailable: {feed.message}</p>
        )}
        {feed.kind === 'ok' && feed.data.length === 0 && (
          <p data-testid="feed-empty">
            No catalogue synced yet. Run: python -m app.market.sync_catalogue --scan
          </p>
        )}
        {feed.kind === 'ok' && feed.data.length > 0 && (
          <FeedPanel summary={summarise(feed.data)} rows={feed.data} />
        )}
      </section>
    </main>
  )
}
