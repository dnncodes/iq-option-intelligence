import type { FeedState } from './dashboard'
import { getJson, isNum, isNumOrNull, isObj, isStr } from './http'

export type Outcome = 'WIN' | 'LOSS' | 'TIE' | 'UNRESOLVED' | 'PENDING'

export interface HistoryEntry {
  key: string
  instrument_id: number
  symbol: string
  strategy_id: string
  time: string
  expiry_seconds: number
  direction: 'BUY' | 'SELL'
  outcome: Outcome
}

export interface HistorySummary {
  signals: number
  wins: number
  losses: number
  ties: number
  unresolved: number
  pending: number
  decided: number
  win_rate: number | null
  interval: [number, number] | null
  min_decided: number
  validated: boolean
}

export interface History {
  source: string
  summary: HistorySummary
  entries: HistoryEntry[]
  total: number
  limit: number
  offset: number
  // Fields the log does not hold, each with the reason. The page shows the reason, not a number.
  unavailable: Record<string, string>
  feed: { state: FeedState; age_seconds: number | null; last_bar_at: string | null }
}

const OUTCOMES = ['WIN', 'LOSS', 'TIE', 'UNRESOLVED', 'PENDING']
const FEEDS = ['LIVE', 'STALE', 'NO_DATA']

const isEntry = (v: unknown): v is HistoryEntry =>
  isObj(v) && isStr(v.key) && isNum(v.instrument_id) && isStr(v.symbol) &&
  isStr(v.strategy_id) && isStr(v.time) && isNum(v.expiry_seconds) &&
  (v.direction === 'BUY' || v.direction === 'SELL') &&
  isStr(v.outcome) && OUTCOMES.includes(v.outcome)

const isSummary = (v: unknown): v is HistorySummary =>
  isObj(v) && ['signals', 'wins', 'losses', 'ties', 'unresolved', 'pending', 'decided', 'min_decided']
    .every((k) => isNum(v[k])) &&
  isNumOrNull(v.win_rate) && typeof v.validated === 'boolean' &&
  (v.interval === null || (Array.isArray(v.interval) && v.interval.length === 2 && v.interval.every(isNum)))

export function isHistory(v: unknown): v is History {
  return isObj(v) && isStr(v.source) && isSummary(v.summary) &&
    Array.isArray(v.entries) && v.entries.every(isEntry) &&
    isNum(v.total) && isNum(v.limit) && isNum(v.offset) &&
    isObj(v.unavailable) && Object.values(v.unavailable).every(isStr) &&
    isObj(v.feed) && isStr(v.feed.state) && FEEDS.includes(v.feed.state) &&
    isNumOrNull(v.feed.age_seconds)
}

export async function fetchHistory(
  params: { asset: number; limit: number; offset: number },
  signal?: AbortSignal,
): Promise<History> {
  const q = new URLSearchParams({
    asset: String(params.asset), limit: String(params.limit), offset: String(params.offset),
  })
  const body = await getJson(`/api/history?${q.toString()}`, signal)
  if (!isHistory(body)) throw new Error('Unexpected history response shape')
  return body
}
