import type { HistoryEntry } from '../api/history'
import { expiryLabel } from './format'
import { displaySymbol } from './symbol'

// RFC 4180 quoting. A leading = + - @ is prefixed with a quote so a spreadsheet never evaluates
// a cell as a formula.
export function csvCell(value: string | number): string {
  let text = String(value)
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

const HEADER = ['time_utc', 'asset', 'direction', 'strategy', 'expiry', 'result']

export function entriesToCsv(entries: readonly HistoryEntry[]): string {
  const rows = entries.map((e) => [
    e.time, displaySymbol(e.symbol), e.direction, e.strategy_id, expiryLabel(e.expiry_seconds), e.outcome,
  ])
  return [HEADER, ...rows].map((r) => r.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
