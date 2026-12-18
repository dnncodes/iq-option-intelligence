import { useEffect, useState } from 'react'
import { fetchHealth, type HealthStatus } from './api/health'

type LoadState =
  | { kind: 'loading' }
  | { kind: 'ok'; data: HealthStatus }
  | { kind: 'error'; message: string }

// Phase 1 shell. It shows backend connectivity only. No signals, prices or
// strategy outputs are rendered until their backend phases are verified.
export default function App() {
  const [state, setState] = useState<LoadState>({ kind: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    fetchHealth(controller.signal)
      .then((data) => setState({ kind: 'ok', data }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) return
        const message = err instanceof Error ? err.message : 'Unknown error'
        setState({ kind: 'error', message })
      })
    return () => controller.abort()
  }, [])

  return (
    <main className="shell">
      <header>
        <h1>IQ Option AI Trading Intelligence</h1>
        <p className="tagline">Signal generation only. No order execution.</p>
      </header>

      <section className="panel" aria-label="Backend status">
        <h2>Backend status</h2>
        {state.kind === 'loading' && <p>Checking backend...</p>}
        {state.kind === 'ok' && (
          <p data-testid="backend-status">
            Backend {state.data.status} (version {state.data.version})
          </p>
        )}
        {state.kind === 'error' && (
          <p role="alert" data-testid="backend-error">
            Backend unreachable: {state.message}
          </p>
        )}
      </section>

      <section className="panel" aria-label="Data feed">
        <h2>Market data feed</h2>
        <p>Not connected. The provider adapter is not yet verified (see docs/provider-verification.md).</p>
      </section>
    </main>
  )
}
