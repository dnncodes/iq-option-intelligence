import { vi } from 'vitest'
import type { Dashboard } from '../api/dashboard'
import type { Emitted } from '../api/emitted'
import type { History, HistoryEntry } from '../api/history'

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

export const strategies = [
  { strategy_id: 'strategy_1', name: 'Moving-average crossover (EvertonScript)', status: 'AVAILABLE', direction: 'BUY', reason: null },
  ...[2, 3, 4, 5, 6, 7].map((i) => ({
    strategy_id: `strategy_${i}`, name: `S${i}`, status: 'NOT_IMPLEMENTED', direction: null,
    reason: 'report only; no template loaded (see docs/strategies)',
  })),
]

export function dashboard(over: Partial<Dashboard> = {}): Dashboard {
  return {
    asset: { active_id: 1861, category: 'UNVERIFIED', canonical_symbol: 'EURUSD-op',
      last_scan_status: 'LIVE', last_distinct_closes: 9, last_scanned_at: null,
      classification: { provider: 'iq-option', section: 'binary', category: 'UNVERIFIED',
        category_reason: 'provider does not assign an FX/OTC category; not verified',
        availability: 'AVAILABLE' } },
    payout: { value: 0.8, source: 'config_fallback', verified: false, updated_at: null,
      breakeven: 1 / 1.8, active_id: 1861,
      note: 'assumed in configuration; no broker payout feed is implemented' },
    timeframe: 'M1', expiration: '3m', generated_at: '2026-12-18T17:00:00+00:00',
    feed: { state: 'LIVE', last_bar_at: null, age_seconds: 4, stale_after_seconds: 60 },
    strategies: strategies as Dashboard['strategies'],
    consensus: { state: 'NO_CONSENSUS', direction: null, buy: 1, sell: 0, neutral: 0,
      available: 1, total: 7, total_groups: 5, threshold: 5 },
    final_signal: { direction: null, state: 'NO_CONSENSUS', failed_gate: 'coverage',
      gates: [{ name: 'coverage', passed: false, detail: '1 of 7 strategies available; 6 needed' }],
      probability: { value: null, statistic: null, reason: 'not validated: 0 decided', strategy_1_decided: 0 } },
    top_opportunities: { items: [], reason: '1 of 5 assets have a strategy result' },
    ...over,
  }
}

import type { Instrument } from '../api/instruments'

export function instrument(id: number, symbol: string, over: Partial<Instrument> = {}): Instrument {
  return { instrument_id: id, canonical_symbol: symbol, display_name: symbol, category: 'UNVERIFIED',
    section: 'binary', enabled: 1, is_suspended: 0, name_hint: null, last_status: 'LIVE',
    last_frames: 40, last_scanned_at: null, last_distinct_closes: 10, ...over }
}

export const emittedOk: Emitted = {
  available: true,
  generated_at: '2026-12-20T14:09:00+00:00',
  file_age_minutes: 5,
  slots: [1, 2, 3, 4, 5, 6, 7].map((i) => ({
    strategy_id: `strategy_${i}`, name: `S${i}`,
    state: i === 2 ? 'PROPOSED_ONLY' : i === 5 ? 'NOT_EVALUATED' : 'IN_EMITTER',
    reason: i === 2 ? 'not evaluated by the emitter' : null,
  })) as Extract<Emitted, { available: true }>['slots'],
  signal: {
    family: 'strategy_4.bear_down', direction: 'SELL', instrument_id: 2417, symbol: 'EURUSD-OTC',
    decision_candle_open: '2026-12-20T13:34:00+00:00', decision_candle_age_minutes: 34, stale: true,
    expiry_minutes: 3, passes_pass_mark: false, holm_adjusted_p: 1,
    training: { decided: 70115, wins: 35251, rate: 0.5028, interval: [0.4991, 0.5065] },
    held_out: { decided: 84048, wins: 41764, rate: 0.4969, interval: [0.4935, 0.5003] },
    ev_per_unit: null, family_is_proposed: false, actionable: false,
    reasons: ['Held-out rate is 49.7%, not above 50%.', 'Payout is unverified, so expected value is not computed.'],
  },
  combined_admitted_families: 0,
  note: null,
}

export const UNAVAILABLE = {
  paper_pnl: 'Shown from the paper account once one exists (see the paper section).',
  profit_factor: 'Needs stake and payout per trade, which are not recorded.',
  max_drawdown: 'Needs a balance history, which is not recorded.',
  paper_balance: 'Starts with the first settled paper trade (see the paper section).',
}

export function entry(i: number, outcome: HistoryEntry['outcome'] = 'WIN'): HistoryEntry {
  return { key: `k${i}`, instrument_id: 1861, symbol: 'EURUSD-op', strategy_id: 'strategy_1',
    time: `2026-12-20T14:${String(i).padStart(2, '0')}:00+00:00`, expiry_seconds: 180,
    direction: i % 2 ? 'BUY' : 'SELL', outcome }
}

export function history(over: Partial<History> = {}): History {
  return {
    source: 'telegram_deliveries',
    summary: { signals: 0, wins: 0, losses: 0, ties: 0, unresolved: 0, pending: 0, decided: 0,
      win_rate: null, interval: null, min_decided: 200, validated: false },
    entries: [], total: 0, limit: 50, offset: 0, unavailable: UNAVAILABLE,
    feed: { state: 'NO_DATA', age_seconds: null, last_bar_at: null },
    ...over,
  }
}

type Handler = () => Response

// Routes by URL prefix; anything unlisted answers with the defaults below.
export function mockApi(overrides: Record<string, Handler> = {}) {
  const fetchMock = vi.fn(async (url: string) => {
    for (const key of Object.keys(overrides)) if (url.startsWith(key)) return overrides[key]()
    if (url.startsWith('/api/dashboard')) return json(dashboard())
    if (url.startsWith('/api/emitted')) return json(emittedOk)
    if (url.startsWith('/api/paper')) return json(paperUnavailable)
    if (url.startsWith('/api/history')) return json(history())
    if (url.startsWith('/api/performance')) {
      return json({ asset: 1861, expiration: '3m', strategy: 'strategy_1',
        summary: { decided: 0, wins: 0, losses: 0, ties: 0, unresolved: 0, win_rate: null, interval: null } })
    }
    return json([])
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

export const paperUnavailable = { available: false, reason: 'No paper account yet. Start the paper trader to create it.' }

const summary = (over: Record<string, unknown> = {}) => ({
  open: 0, settled: 0, wins: 0, losses: 0, ties: 0, unresolved: 0, decided: 0, win_rate: null,
  interval: null, validated: false, pnl: 0, ...over,
})

// A valid "available" paper report. Pass overrides to change one part of it.
export function paperReport(over: Record<string, unknown> = {}) {
  return {
    available: true,
    account: {
      name: 'paper-main', currency: 'PAPER', starting_balance: 10000, balance: 10080,
      payout_assumed: 0.8, payout_note: 'Assumed, not a verified broker payout.',
    },
    overall: summary({ settled: 1, wins: 1, decided: 1, win_rate: 1, interval: [0.2, 1], pnl: 80 }),
    pass_mark: summary({ settled: 1, wins: 1, decided: 1, win_rate: 1, interval: [0.2, 1], pnl: 80 }),
    not_pass_mark: summary(),
    trades: [{
      family: 'strategy_5.td_reversal', instrument_id: 1861, direction: 'BUY', expiry_minutes: 3,
      passes_pass_mark: true, proposed: false, stake: 100, entry_price: 1.1, exit_price: 1.101,
      status: 'SETTLED', outcome: 'WIN', pnl: 80, opened_at: '2026-12-21T12:52:00Z',
      settled_at: '2026-12-21T12:55:00Z',
    }],
    note: 'Simulated trades on the emitter signal. No order is placed anywhere.',
    ...over,
  }
}
