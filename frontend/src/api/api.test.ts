import { afterEach, describe, expect, it, vi } from 'vitest'
import { dashboard, emittedOk, entry, history, json, paperReport, strategies } from '../testing/fixtures'
import { fetchDashboard, fetchPerformance, type Dashboard } from './dashboard'
import { fetchEmitted } from './emitted'
import { fetchHistory } from './history'
import { parsePaper } from './paper'

afterEach(() => vi.unstubAllGlobals())

const stub = (body: unknown, status = 200) => vi.stubGlobal('fetch', vi.fn(async () => json(body, status)))

describe('dashboard client', () => {
  const params = { asset: 1861, timeframe: 'M1', expiration: '3m' } as const

  it('accepts a well-formed dashboard', async () => {
    stub(dashboard())
    expect((await fetchDashboard(params)).strategies).toHaveLength(7)
  })

  it('rejects a dashboard without all seven strategies', async () => {
    stub(dashboard({ strategies: strategies.slice(0, 3) as Dashboard['strategies'] }))
    await expect(fetchDashboard(params)).rejects.toThrow('Unexpected dashboard response shape')
  })

  it('rejects a performance payload without a summary', async () => {
    stub({ asset: 1861 })
    await expect(fetchPerformance({ asset: 1861, expiration: '3m' })).rejects.toThrow('Unexpected performance')
  })

  it('turns a non-2xx answer into an error', async () => {
    stub({}, 503)
    await expect(fetchDashboard(params)).rejects.toThrow('HTTP 503')
  })
})

describe('emitter client', () => {
  it('accepts an available payload and an unavailable one', async () => {
    stub(emittedOk)
    expect((await fetchEmitted()).available).toBe(true)
    stub({ available: false, reason: 'no emitter output yet' })
    expect(await fetchEmitted()).toEqual({ available: false, reason: 'no emitter output yet' })
  })

  it('accepts a run with no candidate', async () => {
    stub({ ...emittedOk, signal: null })
    const e = await fetchEmitted()
    expect(e.available && e.signal).toBeNull()
  })

  it.each([
    ['six slots', { ...emittedOk, slots: (emittedOk as { slots: unknown[] }).slots.slice(0, 6) }],
    ['unknown slot state', { ...emittedOk, slots: (emittedOk as { slots: object[] }).slots.map((s) => ({ ...s, state: 'WORKING' })) }],
    ['rate as a string', { ...emittedOk, signal: { ...(emittedOk as { signal: object }).signal, held_out: { decided: 1, wins: 1, rate: '1', interval: [0, 1] } } }],
    ['unavailable without a reason', { available: false }],
    ['not an object', []],
  ])('rejects %s', async (_name, body) => {
    stub(body)
    await expect(fetchEmitted()).rejects.toThrow('Unexpected emitter response shape')
  })
})

describe('history client', () => {
  const params = { asset: 1861, limit: 50, offset: 0 }

  it('sends the paging parameters and accepts a valid log', async () => {
    const fetchMock = vi.fn(async () => json(history({ entries: [entry(1)], total: 1 })))
    vi.stubGlobal('fetch', fetchMock)
    expect((await fetchHistory({ ...params, offset: 50 })).entries).toHaveLength(1)
    expect((fetchMock.mock.calls[0] as unknown as [string])[0]).toBe('/api/history?asset=1861&limit=50&offset=50')
  })

  it.each([
    ['unknown outcome', history({ entries: [{ ...entry(1), outcome: 'MAYBE' as never }] })],
    ['direction not BUY or SELL', history({ entries: [{ ...entry(1), direction: 'HOLD' as never }] })],
    ['summary missing a count', { ...history(), summary: { signals: 0 } }],
    ['unknown feed state', { ...history(), feed: { state: 'ON', age_seconds: null, last_bar_at: null } }],
    ['unavailable not strings', { ...history(), unavailable: { paper_pnl: 3 } }],
  ])('rejects %s', async (_name, body) => {
    stub(body)
    await expect(fetchHistory(params)).rejects.toThrow('Unexpected history response shape')
  })
})

describe('parsePaper', () => {
  it('accepts an unavailable report with its reason', () => {
    expect(parsePaper({ available: false, reason: 'none yet' })).toEqual({ available: false, reason: 'none yet' })
  })

  it('accepts a complete available report', () => {
    expect(parsePaper(paperReport()).available).toBe(true)
  })

  it.each([
    ['available without account', { available: true }],
    ['unavailable without reason', { available: false }],
    ['not an object', []],
    ['trade with a bad direction', paperReport({ trades: [{ ...paperReport().trades[0], direction: 'HOLD' }] })],
    ['summary without validated flag', paperReport({ overall: { ...paperReport().overall, validated: 'yes' } })],
  ])('rejects %s', (_name, body) => {
    expect(() => parsePaper(body)).toThrow('Unexpected paper report shape')
  })
})

describe('dashboard contract: gates and the fail-closed invariant', () => {
  const params = { asset: 1861, timeframe: 'M1', expiration: '3m' } as const
  const probability = { value: null, statistic: null, reason: 'r', strategy_1_decided: 0 }
  const finalSignal = (over: object) => ({
    direction: null, state: 'NO_CONSENSUS', failed_gate: 'coverage',
    gates: [{ name: 'coverage', passed: false, detail: '2 of 7 strategies available' }],
    probability, ...over,
  }) as Dashboard['final_signal']

  it('accepts validated gates with a final direction', async () => {
    stub(dashboard({ final_signal: finalSignal({
      direction: 'BUY', state: 'CONSENSUS', failed_gate: null,
      gates: [{ name: 'combined_sample', passed: true, detail: 'validated' }] }) }))
    expect((await fetchDashboard(params)).final_signal.direction).toBe('BUY')
  })

  it('rejects a gate item that is missing its detail', async () => {
    stub(dashboard({ final_signal: finalSignal({ gates: [{ name: 'coverage', passed: false }] }) }))
    await expect(fetchDashboard(params)).rejects.toThrow('Unexpected dashboard response shape')
  })

  it('rejects a payload that shows a direction while a gate has failed', async () => {
    stub(dashboard({ final_signal: finalSignal({ direction: 'BUY', state: 'CONSENSUS' }) }))
    await expect(fetchDashboard(params)).rejects.toThrow('Unexpected dashboard response shape')
  })

  it('rejects a consensus without the group count', async () => {
    stub(dashboard({ consensus: { state: 'NO_CONSENSUS', direction: null, buy: 1, sell: 0,
      neutral: 0, available: 1, total: 7, threshold: 4 } as Dashboard['consensus'] }))
    await expect(fetchDashboard(params)).rejects.toThrow('Unexpected dashboard response shape')
  })
})
