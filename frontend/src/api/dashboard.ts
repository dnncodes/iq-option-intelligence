import { getJson, isNum, isNumOrNull, isObj, isStrOrNull } from './http'

// One validation gate: its name, whether it passed, and the reason in plain words.
function isGate(v: unknown): boolean {
  return isObj(v) && typeof v.name === 'string' && typeof v.passed === 'boolean' &&
    typeof v.detail === 'string'
}

export type Timeframe = 'M1' | 'M5' | 'M15' | 'M30' | 'H1'
export type Expiration = '1m' | '2m' | '3m' | '5m' | '10m' | '15m'
export type StrategyStatus = 'AVAILABLE' | 'INSUFFICIENT_DATA' | 'NOT_IMPLEMENTED'
export type FeedState = 'LIVE' | 'STALE' | 'NO_DATA'

export interface StrategyCard {
  strategy_id: string
  name: string
  status: StrategyStatus
  direction: 'BUY' | 'SELL' | 'NEUTRAL' | null
  reason: string | null
}

export type PayoutSource = 'live_feed' | 'config_fallback' | 'unverified'

export interface Classification {
  provider: string | null
  section: string | null
  category: string | null
  category_reason: string
  availability: 'AVAILABLE' | 'SUSPENDED' | 'DISABLED' | null
}

export interface Payout {
  value: number
  source: PayoutSource
  verified: boolean
  updated_at: string | null
  breakeven: number
  active_id: number
  note: string
}

export interface Cadence {
  cadence_seconds: number
  last_emitted_at: string | null
  last_tier: string | null
  next_due_at: string | null
  seconds_until_due: number | null
}

export interface Dashboard {
  payout?: Payout
  cadence?: Cadence
  asset: {
    active_id: number
    category: string | null
    classification?: Classification
    canonical_symbol: string | null
    last_scan_status: string | null
    last_distinct_closes: number | null
    last_scanned_at: string | null
  }
  timeframe: Timeframe
  expiration: Expiration
  generated_at: string
  feed: {
    state: FeedState
    last_bar_at: string | null
    age_seconds: number | null
    stale_after_seconds: number
    // Seconds this machine's clock is behind the newest bar. Absent from older servers.
    clock_skew_seconds?: number
  }
  strategies: StrategyCard[]
  consensus: {
    state: 'CONSENSUS' | 'NO_CONSENSUS'
    direction: 'BUY' | 'SELL' | null
    buy: number
    sell: number
    neutral: number
    available: number
    total: number
    total_groups: number
    threshold: number
  }
  final_signal: {
    direction: 'BUY' | 'SELL' | null
    state: 'CONSENSUS' | 'NO_CONSENSUS' | 'FEED_NOT_LIVE' | 'NOT_VALIDATED'
    failed_gate: string | null
    gates: { name: string; passed: boolean; detail: string }[]
    probability: {
      value: number | null
      statistic: 'lower_95_bound' | null
      reason: string
      strategy_1_decided: number
    }
  }
  top_opportunities: { items: unknown[]; reason: string }
}

export interface Performance {
  asset: number
  expiration: Expiration
  strategy: string
  summary: {
    decided: number
    wins: number
    losses: number
    ties: number
    unresolved: number
    win_rate: number | null
    interval: [number, number] | null
  }
}

const STATUSES = ['AVAILABLE', 'INSUFFICIENT_DATA', 'NOT_IMPLEMENTED']
const FEEDS = ['LIVE', 'STALE', 'NO_DATA']

function isStrategy(v: unknown): v is StrategyCard {
  return isObj(v) && typeof v.strategy_id === 'string' && typeof v.name === 'string' &&
    typeof v.status === 'string' && STATUSES.includes(v.status) &&
    (v.direction === null || ['BUY', 'SELL', 'NEUTRAL'].includes(v.direction as string)) &&
    isStrOrNull(v.reason)
}

function isPayout(v: unknown): v is Payout {
  return isObj(v) && isNum(v.value) && typeof v.verified === 'boolean' && isNum(v.breakeven) &&
    ['live_feed', 'config_fallback', 'unverified'].includes(String(v.source))
}

function isCadence(v: unknown): v is Cadence {
  return isObj(v) && isNum(v.cadence_seconds) &&
    (v.last_emitted_at === null || typeof v.last_emitted_at === 'string') &&
    (v.last_tier === null || typeof v.last_tier === 'string') &&
    (v.next_due_at === null || typeof v.next_due_at === 'string') &&
    (v.seconds_until_due === null || isNum(v.seconds_until_due))
}

function isDashboard(v: unknown): v is Dashboard {
  if (!isObj(v)) return false
  const { asset, feed, strategies, consensus, final_signal: fs, top_opportunities: top } = v
  return isObj(asset) && isNum(asset.active_id) &&
    isObj(feed) && typeof feed.state === 'string' && FEEDS.includes(feed.state) &&
    isNumOrNull(feed.age_seconds) && isNum(feed.stale_after_seconds) &&
    (feed.clock_skew_seconds === undefined || isNum(feed.clock_skew_seconds)) &&
    (v.payout === undefined || isPayout(v.payout)) &&
    (v.cadence === undefined || isCadence(v.cadence)) &&
    Array.isArray(strategies) && strategies.length === 7 && strategies.every(isStrategy) &&
    isObj(consensus) && isNum(consensus.available) && isNum(consensus.threshold) &&
    isNum(consensus.total_groups) &&
    isObj(fs) && isObj(fs.probability) && Array.isArray(fs.gates) && fs.gates.every(isGate) &&
    (fs.failed_gate === null || typeof fs.failed_gate === 'string') &&
    // Fail closed: a blocked gate can never coexist with a final direction.
    (fs.failed_gate === null || fs.direction === null) &&
    isNumOrNull(fs.probability.value) && isStrOrNull(fs.probability.statistic) &&
    typeof fs.probability.reason === 'string' &&
    isObj(top) && Array.isArray(top.items) && typeof top.reason === 'string'
}

export async function fetchDashboard(
  params: { asset: number; timeframe: Timeframe; expiration: Expiration },
  signal?: AbortSignal,
): Promise<Dashboard> {
  const q = new URLSearchParams({
    asset: String(params.asset), timeframe: params.timeframe, expiration: params.expiration,
  })
  const body = await getJson(`/api/dashboard?${q.toString()}`, signal)
  if (!isDashboard(body)) throw new Error('Unexpected dashboard response shape')
  return body
}

export async function fetchPerformance(
  params: { asset: number; expiration: Expiration },
  signal?: AbortSignal,
): Promise<Performance> {
  const q = new URLSearchParams({ asset: String(params.asset), expiration: params.expiration })
  const body = await getJson(`/api/performance?${q.toString()}`, signal)
  if (!isObj(body) || !isObj(body.summary) || !isNum(body.summary.decided)) {
    throw new Error('Unexpected performance response shape')
  }
  return body as unknown as Performance
}
