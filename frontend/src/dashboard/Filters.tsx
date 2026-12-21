import type { Expiration, Timeframe } from '../api/dashboard'
import type { Instrument } from '../api/instruments'

const TIMEFRAMES: Timeframe[] = ['M1', 'M5', 'M15', 'M30', 'H1']
const EXPIRATIONS: Expiration[] = ['1m', '2m', '3m', '5m', '10m', '15m']

interface Props {
  assets: Instrument[]
  asset: number
  timeframe: Timeframe
  expiration: Expiration
  onAsset: (id: number) => void
  onTimeframe: (t: Timeframe) => void
  onExpiration: (e: Expiration) => void
}

const isSelectable = (a: Instrument) => a.enabled === 1 && a.is_suspended === 0

// The list offers enabled instruments only. The selected asset is always included, so the
// control never shows a different asset from the one the page is analysing.
export function assetOptions(assets: Instrument[], selected: number) {
  const options = assets.filter(isSelectable).map((a) => ({ id: a.instrument_id, label: a.canonical_symbol }))
  if (options.some((o) => o.id === selected)) return options
  const current = assets.find((a) => a.instrument_id === selected)
  const label = current ? `${current.canonical_symbol} (disabled in catalogue)` : `Asset ${selected}`
  return [{ id: selected, label }, ...options]
}

export function Filters(p: Props) {
  return (
    <section className="filters" aria-label="Filters">
      <div className="filter">
        <span className="label">Market filter</span>
        <div className="chips">
          <button className="chip active" aria-pressed="true">All</button>
          <button className="chip" disabled title="No provider classification yet">Spot</button>
          <button className="chip" disabled title="No provider classification yet">OTC</button>
        </div>
      </div>
      <label className="filter">
        <span className="label">Asset</span>
        <select value={p.asset} onChange={(e) => p.onAsset(Number(e.target.value))}
          aria-label="Asset">
          {assetOptions(p.assets, p.asset).map((o) => (
            <option key={o.id} value={o.id}>{o.label}</option>
          ))}
        </select>
      </label>
      <div className="filter">
        <span className="label">Timeframe</span>
        <div className="chips">
          {TIMEFRAMES.map((t) => (
            <button key={t} className={`chip ${t === p.timeframe ? 'active' : ''}`}
              aria-pressed={t === p.timeframe} onClick={() => p.onTimeframe(t)}>{t}</button>
          ))}
        </div>
      </div>
      <div className="filter">
        <span className="label">Expiration</span>
        <div className="chips">
          {EXPIRATIONS.map((e) => (
            <button key={e} className={`chip ${e === p.expiration ? 'active' : ''}`}
              aria-pressed={e === p.expiration} onClick={() => p.onExpiration(e)}>{e}</button>
          ))}
        </div>
      </div>
    </section>
  )
}
