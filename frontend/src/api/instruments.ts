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
