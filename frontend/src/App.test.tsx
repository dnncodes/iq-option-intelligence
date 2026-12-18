import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import App from './App'
import { fetchHealth } from './api/health'
import { fetchInstruments, summarise, type Instrument } from './api/instruments'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const row = (over: Partial<Instrument>): Instrument => ({
  instrument_id: 1, canonical_symbol: 'EURUSD-op', display_name: 'front.EURUSD-op',
  category: 'UNVERIFIED', section: 'binary', enabled: 1, is_suspended: 0,
  name_hint: 'NO_OTC_IN_NAME', last_status: 'LIVE', last_frames: 30,
  last_scanned_at: '2026-12-18T10:00:00', last_distinct_closes: 9, ...over,
})

describe('fetchHealth', () => {
  it('returns a validated health payload', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 })))
    await expect(fetchHealth()).resolves.toEqual({ status: 'ok', version: '0.1.0' })
  })

  it('rejects an unexpected response shape', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ nope: true }), { status: 200 })))
    await expect(fetchHealth()).rejects.toThrow('Unexpected health response shape')
  })
})

describe('fetchInstruments', () => {
  it('rejects a malformed entry instead of showing partial data', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify([{ instrument_id: 'x' }]), { status: 200 })))
    await expect(fetchInstruments()).rejects.toThrow('Unexpected instruments response shape')
  })

  it('rejects HTTP errors', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('x', { status: 500 })))
    await expect(fetchInstruments()).rejects.toThrow('HTTP 500')
  })
})

describe('summarise', () => {
  it('separates moving, flat, silent and error from scan evidence', () => {
    const s = summarise([
      row({ instrument_id: 1 }),
      row({ instrument_id: 2, last_distinct_closes: 1 }),
      row({ instrument_id: 3, last_status: 'SILENT', last_frames: 0, last_distinct_closes: 0 }),
      row({ instrument_id: 4, last_status: 'ERROR', last_frames: 0, last_distinct_closes: 0 }),
      row({ instrument_id: 5, enabled: 1, is_suspended: 1, last_status: null, last_frames: null, last_distinct_closes: null }),
    ])
    expect(s).toEqual({ total: 5, available: 4, scanned: 4, live: 2, moving: 1, flat: 1, silent: 1, error: 1 })
  })
})

describe('App', () => {
  it('shows backend status and the catalogue summary', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (url === '/api/health') return new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 })
      return new Response(JSON.stringify([row({})]), { status: 200 })
    }))
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('backend-status').textContent).toContain('Backend ok'))
    await waitFor(() => expect(screen.getByTestId('feed-summary').textContent).toContain('Moving1'))
    expect(screen.getByText('EURUSD-op')).toBeTruthy()
  })

  it('shows an alert when the backend is unreachable', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new Error('connection refused') }))
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('backend-error').textContent).toContain('connection refused'))
  })

  it('explains an empty catalogue and how to sync it', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (url === '/api/health') return new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 })
      return new Response('[]', { status: 200 })
    }))
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('feed-empty').textContent).toContain('sync_catalogue'))
  })

  it('never states a feed is connected when the catalogue is unavailable', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('x', { status: 500 })))
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('feed-error').textContent).toContain('HTTP 500'))
    expect(screen.queryByText(/Not connected/)).toBeNull()
  })
})
