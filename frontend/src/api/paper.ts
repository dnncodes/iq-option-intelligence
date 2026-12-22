// The paper account's report. Read only: the paper trader writes it, the browser never does.
// A body that does not match the shape is an error, never partial data.
import { getJson, isNum, isNumOrNull, isObj, isStr, isStrOrNull } from './http'

export interface PaperSummary {
  open: number
  settled: number
  wins: number
  losses: number
  ties: number
  unresolved: number
  decided: number
  win_rate: number | null
  interval: [number, number] | null
  validated: boolean
  pnl: number
}

export interface PaperTrade {
  family: string
  instrument_id: number
  direction: 'BUY' | 'SELL'
  expiry_minutes: number
  passes_pass_mark: boolean
  proposed: boolean
  stake: number
  entry_price: number
  exit_price: number | null
  status: 'OPEN' | 'SETTLED'
  outcome: string | null
  pnl: number | null
  opened_at: string
  settled_at: string | null
}

export type PaperReport =
  | { available: false; reason: string }
  | {
      available: true
      account: {
        name: string
        currency: string
        starting_balance: number
        balance: number
        payout_assumed: number
        payout_note: string
      }
      overall: PaperSummary
      pass_mark: PaperSummary
      not_pass_mark: PaperSummary
      trades: PaperTrade[]
      note: string
    }

const SUMMARY_KEYS = ['open', 'settled', 'wins', 'losses', 'ties', 'unresolved', 'decided', 'pnl']

function isInterval(v: unknown): v is [number, number] | null {
  return v === null || (Array.isArray(v) && v.length === 2 && v.every(isNum))
}

function isSummary(v: unknown): v is PaperSummary {
  return isObj(v) && SUMMARY_KEYS.every((k) => isNum(v[k])) && isNumOrNull(v.win_rate)
    && isInterval(v.interval) && typeof v.validated === 'boolean'
}

function isTrade(v: unknown): v is PaperTrade {
  return isObj(v) && isStr(v.family) && isNum(v.instrument_id)
    && (v.direction === 'BUY' || v.direction === 'SELL') && isNum(v.expiry_minutes)
    && typeof v.passes_pass_mark === 'boolean' && typeof v.proposed === 'boolean'
    && isNum(v.stake) && isNum(v.entry_price) && isNumOrNull(v.exit_price)
    && (v.status === 'OPEN' || v.status === 'SETTLED') && isStrOrNull(v.outcome)
    && isNumOrNull(v.pnl) && isStr(v.opened_at) && isStrOrNull(v.settled_at)
}

export function parsePaper(raw: unknown): PaperReport {
  if (!isObj(raw) || typeof raw.available !== 'boolean') {
    throw new Error('Unexpected paper report shape')
  }
  if (!raw.available) {
    if (!isStr(raw.reason)) throw new Error('Unexpected paper report shape')
    return { available: false, reason: raw.reason }
  }
  const a = raw.account
  if (!isObj(a) || !isStr(a.name) || !isStr(a.currency) || !isNum(a.starting_balance)
    || !isNum(a.balance) || !isNum(a.payout_assumed) || !isStr(a.payout_note)
    || !isSummary(raw.overall) || !isSummary(raw.pass_mark) || !isSummary(raw.not_pass_mark)
    || !Array.isArray(raw.trades) || !raw.trades.every(isTrade) || !isStr(raw.note)) {
    throw new Error('Unexpected paper report shape')
  }
  return {
    available: true,
    account: {
      name: a.name, currency: a.currency, starting_balance: a.starting_balance,
      balance: a.balance, payout_assumed: a.payout_assumed, payout_note: a.payout_note,
    },
    overall: raw.overall, pass_mark: raw.pass_mark, not_pass_mark: raw.not_pass_mark,
    trades: raw.trades, note: raw.note,
  }
}

export async function fetchPaper(signal?: AbortSignal): Promise<PaperReport> {
  return parsePaper(await getJson('/api/paper', signal))
}
