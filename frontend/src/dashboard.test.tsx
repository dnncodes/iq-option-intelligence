import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import App from './App'
import { fetchDashboard, fetchPerformance, type Dashboard } from './api/dashboard'
import { Header } from './dashboard/Header'
import { StrategyGrid } from './dashboard/StrategyGrid'
import { FinalSignalCard } from './dashboard/Summary'
import { assetOptions } from './dashboard/Filters'
import type { Instrument } from './api/instruments'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const strategies = [
  { strategy_id: 'strategy_1', name: 'Moving-average crossover (EvertonScript)', status: 'AVAILABLE', direction: 'BUY', reason: null },
  ...[2, 3, 4, 5, 6, 7].map((i) => ({
    strategy_id: `strategy_${i}`, name: `S${i}`, status: 'NOT_IMPLEMENTED', direction: null,
    reason: 'report only; no template loaded (see docs/strategies)',
  })),
]

function sample(over: Partial<Dashboard> = {}): Dashboard {
  return {
    asset: { active_id: 1861, category: 'UNVERIFIED', canonical_symbol: 'EURUSD-op',
      last_scan_status: 'LIVE', last_distinct_closes: 9, last_scanned_at: null },
    timeframe: 'M1', expiration: '3m', generated_at: '2026-12-18T17:00:00+00:00',
    feed: { state: 'LIVE', last_bar_at: null, age_seconds: 4, stale_after_seconds: 60 },
    strategies: strategies as Dashboard['strategies'],
    consensus: { state: 'NO_CONSENSUS', direction: null, buy: 1, sell: 0, neutral: 0,
      available: 1, total: 7, threshold: 5 },
    final_signal: { direction: null, state: 'NO_CONSENSUS',
      probability: { value: null, statistic: null, reason: 'not validated: 0 decided', strategy_1_decided: 0 } },
    top_opportunities: { items: [], reason: '1 of 5 assets have a strategy result' },
    ...over,
  }
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

describe('client validation', () => {
  it('accepts a well-formed dashboard', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(sample())))
    const d = await fetchDashboard({ asset: 1861, timeframe: 'M1', expiration: '3m' })
    expect(d.strategies).toHaveLength(7)
  })

  it('rejects a dashboard without all seven strategies', async () => {
    const bad = sample({ strategies: strategies.slice(0, 3) as Dashboard['strategies'] })
    vi.stubGlobal('fetch', vi.fn(async () => json(bad)))
    await expect(fetchDashboard({ asset: 1861, timeframe: 'M1', expiration: '3m' }))
      .rejects.toThrow('Unexpected dashboard response shape')
  })

  it('rejects a performance payload without a summary', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ asset: 1861 })))
    await expect(fetchPerformance({ asset: 1861, expiration: '3m' })).rejects.toThrow('Unexpected performance')
  })
})

describe('honest states', () => {
  it('shows a stale banner with the age when the feed is stale', () => {
    render(<Header data={sample({ feed: { state: 'STALE', last_bar_at: null, age_seconds: 1400, stale_after_seconds: 60 } })} />)
    expect(screen.getByTestId('stale-banner').textContent).toContain('1400s')
  })

  it('labels unimplemented strategies and shows direction only when available', () => {
    render(<StrategyGrid strategies={strategies as Dashboard['strategies']} />)
    expect(screen.getByTestId('card-strategy_1').textContent).toContain('BUY')
    expect(screen.getByTestId('card-strategy_2').textContent).toContain('Not implemented')
    expect(screen.queryByText(/%/)).toBeNull()
  })

  it('shows NO SIGNAL and never a percentage when probability is not validated', () => {
    render(<FinalSignalCard data={sample()} />)
    expect(screen.getByText('NO SIGNAL')).toBeTruthy()
    expect(screen.getByTestId('probability').textContent).toBe('Probability: not validated')
    expect(screen.queryByText(/%/)).toBeNull()
  })

  it('labels a value as a lower 95% bound only when the API names that statistic', () => {
    render(<FinalSignalCard data={sample({ final_signal: { direction: 'BUY', state: 'CONSENSUS',
      probability: { value: 0.62, statistic: 'lower_95_bound', reason: 'lower bound', strategy_1_decided: 900 } } })} />)
    expect(screen.getByTestId('probability').textContent).toBe('Lower 95% bound: 62.0%')
  })

  it('withholds a value that does not declare its statistic', () => {
    render(<FinalSignalCard data={sample({ final_signal: { direction: 'BUY', state: 'CONSENSUS',
      probability: { value: 0.62, statistic: null, reason: 'unlabelled', strategy_1_decided: 900 } } })} />)
    expect(screen.getByTestId('probability').textContent).toBe('Probability: not validated')
    expect(screen.queryByText(/62/)).toBeNull()
  })
})

describe('App', () => {
  function route(overrides: Record<string, () => Response> = {}) {
    return vi.fn(async (url: string) => {
      for (const key of Object.keys(overrides)) if (url.startsWith(key)) return overrides[key]()
      if (url.startsWith('/api/dashboard')) return json(sample())
      if (url.startsWith('/api/performance')) return json({ asset: 1861, expiration: '3m', strategy: 'strategy_1',
        summary: { decided: 0, wins: 0, losses: 0, ties: 0, unresolved: 0, win_rate: null, interval: null } })
      return json([])
    })
  }

  it('renders the dashboard from the API and labels missing values', async () => {
    vi.stubGlobal('fetch', route())
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('feed-state').textContent).toContain('Live market feed'))
    expect(screen.getByTestId('card-strategy_1').textContent).toContain('BUY')
    expect(screen.getByTestId('probability').textContent).toBe('Probability: not validated')
    expect(screen.getByTestId('opportunities').textContent).toContain('1 of 5')
  })

  it('reports a failed dashboard request instead of showing stale numbers', async () => {
    vi.stubGlobal('fetch', route({ '/api/dashboard': () => new Response('x', { status: 500 }) }))
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('app-error').textContent).toContain('HTTP 500'))
    expect(screen.queryByTestId('card-strategy_1')).toBeNull()
  })
})

describe('polling failures', () => {
  it('clears the previous numbers when a later poll fails', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      let dashboardCalls = 0
      const empty = { asset: 1861, expiration: '3m', strategy: 'strategy_1',
        summary: { decided: 0, wins: 0, losses: 0, ties: 0, unresolved: 0, win_rate: null, interval: null } }
      vi.stubGlobal('fetch', vi.fn(async (url: string) => {
        if (url.startsWith('/api/instruments')) return json([])
        if (url.startsWith('/api/performance')) return json(empty)
        dashboardCalls += 1
        return dashboardCalls === 1 ? json(sample()) : new Response('x', { status: 500 })
      }))
      render(<App />)
      await waitFor(() => expect(screen.getByTestId('card-strategy_1')).toBeTruthy())
      await act(async () => { vi.advanceTimersByTime(5000) })
      await waitFor(() => expect(screen.getByTestId('app-error')).toBeTruthy())
      expect(screen.queryByTestId('card-strategy_1')).toBeNull()
      expect(screen.queryByText('BUY')).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('asset options', () => {
  const inst = (id: number, symbol: string, enabled: number): Instrument => ({
    instrument_id: id, canonical_symbol: symbol, display_name: symbol, category: 'UNVERIFIED',
    section: 'binary', enabled, is_suspended: 0, name_hint: null, last_status: null,
    last_frames: null, last_scanned_at: null, last_distinct_closes: null,
  })
  const list = [inst(76, 'EURUSD-OTC', 1), inst(1861, 'EURUSD-op', 0)]

  it('lists only enabled instruments when the selection is one of them', () => {
    expect(assetOptions(list, 76).map((o) => o.id)).toEqual([76])
  })

  it('keeps a disabled selected asset visible and labels it', () => {
    const opts = assetOptions(list, 1861)
    expect(opts[0]).toEqual({ id: 1861, label: 'EURUSD-op (disabled in catalogue)' })
    expect(opts.map((o) => o.id)).toEqual([1861, 76])
  })

  it('falls back to the id when the instrument list has not loaded', () => {
    expect(assetOptions([], 1861)).toEqual([{ id: 1861, label: 'Asset 1861' }])
  })
})
