import { getJson, isNum, isNumOrNull, isObj, isStr, isStrOrNull } from './http'

export type SlotState = 'IN_EMITTER' | 'PROPOSED_ONLY' | 'BLOCKED' | 'NOT_EVALUATED'

export interface Slot {
  strategy_id: string
  name: string
  state: SlotState
  reason: string | null
}

// A win rate is always carried with its sample size and interval, never alone.
export interface RateBlock {
  decided: number
  wins: number
  rate: number
  interval: [number, number]
}

export interface EmittedSignal {
  family: string | null
  direction: 'BUY' | 'SELL' | null
  instrument_id: number | null
  symbol: string | null
  decision_candle_open: string | null
  decision_candle_age_minutes: number | null
  stale: boolean
  expiry_minutes: number | null
  passes_pass_mark: boolean
  holm_adjusted_p: number | null
  training: RateBlock | null
  held_out: RateBlock | null
  ev_per_unit: number | null
  family_is_proposed: boolean
  reasons: string[]
  actionable: boolean
}

export type Emitted =
  | { available: false; reason: string }
  | {
      available: true
      generated_at: string | null
      file_age_minutes: number | null
      slots: Slot[]
      signal: EmittedSignal | null
      combined_admitted_families: number | null
      note: string | null
    }

const SLOT_STATES = ['IN_EMITTER', 'PROPOSED_ONLY', 'BLOCKED', 'NOT_EVALUATED']

const isSlot = (v: unknown): v is Slot =>
  isObj(v) && isStr(v.strategy_id) && isStr(v.name) && isStr(v.state) &&
  SLOT_STATES.includes(v.state) && isStrOrNull(v.reason)

const isRate = (v: unknown): v is RateBlock =>
  isObj(v) && isNum(v.decided) && isNum(v.wins) && isNum(v.rate) &&
  Array.isArray(v.interval) && v.interval.length === 2 && v.interval.every(isNum)

const isRateOrNull = (v: unknown) => v === null || isRate(v)

const isSignal = (v: unknown): v is EmittedSignal =>
  isObj(v) && isStrOrNull(v.family) &&
  (v.direction === null || v.direction === 'BUY' || v.direction === 'SELL') &&
  isNumOrNull(v.instrument_id) && isStrOrNull(v.symbol) &&
  isStrOrNull(v.decision_candle_open) && isNumOrNull(v.decision_candle_age_minutes) &&
  typeof v.stale === 'boolean' && isNumOrNull(v.expiry_minutes) &&
  typeof v.passes_pass_mark === 'boolean' && isNumOrNull(v.holm_adjusted_p) &&
  isRateOrNull(v.training) && isRateOrNull(v.held_out) && isNumOrNull(v.ev_per_unit) &&
  typeof v.family_is_proposed === 'boolean' && typeof v.actionable === 'boolean' &&
  Array.isArray(v.reasons) && v.reasons.every(isStr)

export function isEmitted(v: unknown): v is Emitted {
  if (!isObj(v) || typeof v.available !== 'boolean') return false
  if (!v.available) return isStr(v.reason)
  return isStrOrNull(v.generated_at) && isNumOrNull(v.file_age_minutes) &&
    Array.isArray(v.slots) && v.slots.length === 7 && v.slots.every(isSlot) &&
    (v.signal === null || isSignal(v.signal)) && isNumOrNull(v.combined_admitted_families) &&
    isStrOrNull(v.note)
}

export async function fetchEmitted(signal?: AbortSignal): Promise<Emitted> {
  const body = await getJson('/api/emitted', signal)
  if (!isEmitted(body)) throw new Error('Unexpected emitter response shape')
  return body
}
