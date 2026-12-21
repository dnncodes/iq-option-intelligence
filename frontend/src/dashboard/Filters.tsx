import type { Expiration, Timeframe } from '../api/dashboard'
import type { Instrument } from '../api/instruments'
import { assetOptions } from '../lib/assets'
import { Chip } from '../ui/parts'

const TIMEFRAMES: Timeframe[] = ['M1', 'M5', 'M15', 'M30', 'H1']
const EXPIRATIONS: Expiration[] = ['1m', '2m', '3m', '5m', '10m', '15m']
const PAYOUTS = ['All', '70%+', '75%+', '80%+', '85%+', '90%+']
const MARKETS = ['Forex', 'Crypto', 'Stocks']

interface Props {
  assets: Instrument[]
  asset: number
  query: string
  timeframe: Timeframe
  expiration: Expiration
  onAsset: (id: number) => void
  onQuery: (q: string) => void
  onTimeframe: (t: Timeframe) => void
  onExpiration: (e: Expiration) => void
}

export function Filters(p: Props) {
  const options = assetOptions(p.assets, p.asset, p.query)
  return (
    <section className="filters" aria-label="Filters">
      <div className="panel filter-row">
        <div className="filter">
          <span className="label">Market</span>
          <div className="chips">
            <Chip active>All</Chip>
            {MARKETS.map((m) => (
              <Chip key={m} disabled title="No provider classification yet">{m}</Chip>
            ))}
          </div>
        </div>
        <div className="filter">
          <span className="label">Payout</span>
          <div className="chips">
            {PAYOUTS.map((m) => (
              <Chip key={m} disabled title="Payouts are not verified yet">{m}</Chip>
            ))}
          </div>
        </div>
        <label className="filter grow">
          <span className="label">Symbol</span>
          <span className="symbol-pick">
            <input type="search" value={p.query} placeholder="Search symbols..."
              onChange={(e) => p.onQuery(e.target.value)} aria-label="Search symbols" />
            <select value={p.asset} onChange={(e) => p.onAsset(Number(e.target.value))}
              aria-label="Asset">
              {options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
            </select>
          </span>
        </label>
      </div>
      <div className="filter-pair">
        <div className="panel filter">
          <span className="label">Analysis timeframe</span>
          <div className="chips">
            {TIMEFRAMES.map((t) => (
              <Chip key={t} active={t === p.timeframe} onClick={() => p.onTimeframe(t)}>{t}</Chip>
            ))}
          </div>
        </div>
        <div className="panel filter">
          <span className="label">Expiration</span>
          <div className="chips">
            {EXPIRATIONS.map((e) => (
              <Chip key={e} active={e === p.expiration} onClick={() => p.onExpiration(e)}>{e}</Chip>
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}
