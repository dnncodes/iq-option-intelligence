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
          {p.assets.map((a) => (
            <option key={a.instrument_id} value={a.instrument_id}>
              {a.canonical_symbol}
            </option>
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
