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

export interface Dashboard {
  asset: {
    active_id: number
    category: string | null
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
    threshold: number
  }
  final_signal: {
    direction: 'BUY' | 'SELL' | null
    state: 'CONSENSUS' | 'NO_CONSENSUS' | 'FEED_NOT_LIVE'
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

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null
const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const isStrOrNull = (v: unknown) => v === null || typeof v === 'string'
const isNumOrNull = (v: unknown) => v === null || isNum(v)
const STATUSES = ['AVAILABLE', 'INSUFFICIENT_DATA', 'NOT_IMPLEMENTED']
const FEEDS = ['LIVE', 'STALE', 'NO_DATA']

function isStrategy(v: unknown): v is StrategyCard {
  return isObj(v) && typeof v.strategy_id === 'string' && typeof v.name === 'string' &&
    typeof v.status === 'string' && STATUSES.includes(v.status) &&
    (v.direction === null || ['BUY', 'SELL', 'NEUTRAL'].includes(v.direction as string)) &&
    isStrOrNull(v.reason)
}

function isDashboard(v: unknown): v is Dashboard {
  if (!isObj(v)) return false
  const { asset, feed, strategies, consensus, final_signal: fs, top_opportunities: top } = v
  return isObj(asset) && isNum(asset.active_id) &&
    isObj(feed) && typeof feed.state === 'string' && FEEDS.includes(feed.state) &&
    isNumOrNull(feed.age_seconds) && isNum(feed.stale_after_seconds) &&
    Array.isArray(strategies) && strategies.length === 7 && strategies.every(isStrategy) &&
    isObj(consensus) && isNum(consensus.available) && isNum(consensus.threshold) &&
    isObj(fs) && isObj(fs.probability) &&
    isNumOrNull(fs.probability.value) && isStrOrNull(fs.probability.statistic) &&
    typeof fs.probability.reason === 'string' &&
    isObj(top) && Array.isArray(top.items) && typeof top.reason === 'string'
}

async function getJson(path: string, signal?: AbortSignal): Promise<unknown> {
  const response = await fetch(path, { signal, headers: { Accept: 'application/json' } })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  return response.json()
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
