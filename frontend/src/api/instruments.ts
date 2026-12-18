export interface Instrument {
  instrument_id: number
  canonical_symbol: string
  display_name: string
  category: string
  section: string | null
  enabled: number | null
  is_suspended: number | null
  name_hint: string | null
  last_status: string | null
  last_frames: number | null
  last_scanned_at: string | null
  last_distinct_closes: number | null
}

export interface FeedSummary {
  total: number
  available: number
  scanned: number
  live: number
  moving: number
  flat: number
  silent: number
  error: number
}

const isNumOrNull = (v: unknown) => v === null || typeof v === 'number'
const isStrOrNull = (v: unknown) => v === null || typeof v === 'string'

function isInstrument(value: unknown): value is Instrument {
  if (typeof value !== 'object' || value === null) return false
  const c = value as Record<string, unknown>
  return (
    typeof c.instrument_id === 'number' &&
    typeof c.canonical_symbol === 'string' &&
    typeof c.display_name === 'string' &&
    typeof c.category === 'string' &&
    isStrOrNull(c.section) &&
    isNumOrNull(c.enabled) &&
    isNumOrNull(c.is_suspended) &&
    isStrOrNull(c.name_hint) &&
    isStrOrNull(c.last_status) &&
    isNumOrNull(c.last_frames) &&
    isStrOrNull(c.last_scanned_at) &&
    isNumOrNull(c.last_distinct_closes)
  )
}

// Validates the shape at runtime; a malformed response is an error, not partial data.
export async function fetchInstruments(signal?: AbortSignal): Promise<Instrument[]> {
  const response = await fetch('/api/instruments', { signal, headers: { Accept: 'application/json' } })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  const body: unknown = await response.json()
  if (!Array.isArray(body) || !body.every(isInstrument)) {
    throw new Error('Unexpected instruments response shape')
  }
  return body
}

// Counts are derived from scan evidence only. "Available" follows the platform rule:
// enabled and not suspended. "Moving" means at least two distinct closing prices.
export function summarise(items: readonly Instrument[]): FeedSummary {
  const s: FeedSummary = { total: items.length, available: 0, scanned: 0, live: 0,
    moving: 0, flat: 0, silent: 0, error: 0 }
  for (const i of items) {
    if (i.enabled === 1 && i.is_suspended === 0) s.available += 1
    if (i.last_status === null) continue
    s.scanned += 1
    if (i.last_status === 'LIVE') s.live += 1
    if (i.last_status === 'SILENT') s.silent += 1
    if (i.last_status === 'ERROR') s.error += 1
    if ((i.last_distinct_closes ?? 0) >= 2) s.moving += 1
    else if (i.last_status === 'LIVE') s.flat += 1
  }
  return s
}
