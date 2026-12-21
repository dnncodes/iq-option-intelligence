import type { Instrument } from '../api/instruments'

const isSelectable = (a: Instrument) => a.enabled === 1 && a.is_suspended === 0

// The list offers enabled instruments that match the search. The selected asset is always
// included, so the control never shows a different asset from the one the page is analysing.
export function assetOptions(assets: Instrument[], selected: number, query = '') {
  const q = query.trim().toLowerCase()
  const options = assets
    .filter(isSelectable)
    .filter((a) => q === '' || a.canonical_symbol.toLowerCase().includes(q))
    .map((a) => ({ id: a.instrument_id, label: a.canonical_symbol }))
  if (options.some((o) => o.id === selected)) return options
  const current = assets.find((a) => a.instrument_id === selected)
  const label = current ? `${current.canonical_symbol} (disabled in catalogue)` : `Asset ${selected}`
  return [{ id: selected, label }, ...options]
}
