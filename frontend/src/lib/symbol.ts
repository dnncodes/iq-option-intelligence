// The catalogue stores the raw symbol ("EURUSD-OTC", "BTCUSD-op"). The platform shows currency
// pairs with a slash and the market suffix in brackets ("EUR/USD (OTC)"). This builds that name
// for display only: ids, searches and API calls keep using the raw symbol.
const QUOTES = 'USD|EUR|GBP|JPY|CHF|CAD|AUD|NZD|ZAR|SGD|INR|COP|TRY|MXN|NOK|SEK|HKD|CNH'
const PAIR = new RegExp(`^([A-Z]{3,5})(${QUOTES})$`)
const SUFFIX = /-(OTC|op)$/i
// Commodity codes that end in USD but are not a pair of two currencies.
const NOT_A_PAIR = new Set(['USOUSD', 'UKOUSD'])

export function displaySymbol(raw: string | null | undefined): string {
  if (!raw) return '—'
  const market = SUFFIX.exec(raw)?.[1]
  const base = raw.replace(SUFFIX, '')
  const pair = base.includes('/') || NOT_A_PAIR.has(base) ? base : base.replace(PAIR, '$1/$2')
  if (!market) return pair
  return market.toUpperCase() === 'OTC' ? `${pair} (OTC)` : pair
}

// A search matches the platform name or the raw symbol, ignoring the slash and the brackets.
export function symbolMatches(raw: string, query: string): boolean {
  const squash = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, '')
  const q = squash(query)
  return q === '' || squash(raw).includes(q) || squash(displaySymbol(raw)).includes(q)
}
