import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import App from './App'
import { fetchHealth } from './api/health'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('fetchHealth', () => {
  it('returns a validated health payload', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 })),
    )
    await expect(fetchHealth()).resolves.toEqual({ status: 'ok', version: '0.1.0' })
  })

  it('rejects an unexpected response shape', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ nope: true }), { status: 200 })))
    await expect(fetchHealth()).rejects.toThrow('Unexpected health response shape')
  })

  it('rejects HTTP errors', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('x', { status: 503 })))
    await expect(fetchHealth()).rejects.toThrow('HTTP 503')
  })
})

describe('App', () => {
  it('shows backend status when the health check succeeds', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 })),
    )
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('backend-status').textContent).toContain('Backend ok'))
  })

  it('shows an alert when the backend is unreachable', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => {
      throw new Error('connection refused')
    }))
    render(<App />)
    await waitFor(() => expect(screen.getByTestId('backend-error').textContent).toContain('connection refused'))
  })

  it('states that no market feed is connected', () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Promise<Response>(() => {})))
    render(<App />)
    expect(screen.getByText(/Not connected/)).toBeTruthy()
  })
})
