import type { Instrument } from '../api/instruments'

// The assets that showed the most distinct closes in the last catalogue scan, among those that are
// enabled, unsuspended and scanned LIVE. This is a measure of recent price movement, not of payout
// or expected return, and the page says so. Ties break on symbol so the order is stable.
export function mostActive(assets: readonly Instrument[], count = 5): Instrument[] {
  return assets
    .filter((a) => a.enabled === 1 && a.is_suspended === 0 && a.last_status === 'LIVE'
      && a.last_distinct_closes !== null)
    .sort((a, b) => (b.last_distinct_closes ?? 0) - (a.last_distinct_closes ?? 0)
      || a.canonical_symbol.localeCompare(b.canonical_symbol))
    .slice(0, count)
}
