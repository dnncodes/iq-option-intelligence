// Display formatting only. No value is computed here that the API did not supply.

export const NO_VALUE = '—'

export function pct(value: number | null | undefined, digits = 1): string {
  return value === null || value === undefined || !Number.isFinite(value)
    ? NO_VALUE
    : `${(value * 100).toFixed(digits)}%`
}

export function interval95(interval: readonly [number, number] | null | undefined): string {
  return interval ? `${pct(interval[0])} to ${pct(interval[1])}` : NO_VALUE
}

export function usd(value: number, fractionDigits = 2): string {
  return new Intl.NumberFormat('en-US', {
    style: 'currency', currency: 'USD',
    minimumFractionDigits: fractionDigits, maximumFractionDigits: fractionDigits,
  }).format(value)
}

const pad = (n: number) => String(n).padStart(2, '0')

// Times are shown in UTC and labelled, so a reader in any zone sees the same clock as the logs.
export function utcClock(iso: string | null | undefined): string {
  if (!iso) return NO_VALUE
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? NO_VALUE : `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} UTC`
}

export function utcDateTime(iso: string | null | undefined): string {
  if (!iso) return NO_VALUE
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return NO_VALUE
  const date = `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`
  return `${date} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} UTC`
}

export function expiryLabel(seconds: number): string {
  return seconds % 60 === 0 ? `${seconds / 60}m` : `${seconds}s`
}

export function minutesAgo(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || !Number.isFinite(minutes)) return NO_VALUE
  return minutes >= 120 ? `${(minutes / 60).toFixed(1)} h` : `${Math.round(minutes)} min`
}
