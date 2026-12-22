import type { Classification, Expiration, Payout, Timeframe } from '../api/dashboard'
import type { Instrument } from '../api/instruments'
import { assetOptions } from '../lib/assets'
import { Chip } from '../ui/parts'

const TIMEFRAMES: Timeframe[] = ['M1', 'M5', 'M15', 'M30', 'H1']
const EXPIRATIONS: Expiration[] = ['1m', '2m', '3m', '5m', '10m', '15m']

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
  classification?: Classification | null
  payout?: Payout | null
}

export function Filters(p: Props) {
  const options = assetOptions(p.assets, p.asset, p.query)
  return (
    <section className="filters" aria-label="Filters">
      <div className="panel filter-row">
        <div className="filter">
          <span className="label">Market</span>
          <div className="chips">
            <Chip active>{p.classification?.provider ?? 'Provider'}</Chip>
            {p.classification?.section && <Chip disabled>{p.classification.section}</Chip>}
            <Chip disabled title={p.classification?.category_reason ?? 'classification unavailable'}>
              {p.classification?.category === 'UNVERIFIED' || !p.classification?.category
                ? 'FX/OTC: unverified' : p.classification.category}
            </Chip>
          </div>
        </div>
        <div className="filter">
          <span className="label">Payout</span>
          <div className="chips">
            {p.payout ? (
              <Chip disabled={!p.payout.verified}
                title={p.payout.verified ? 'verified payout' : p.payout.note}>
                {Math.round(p.payout.value * 100)}% {p.payout.verified ? 'verified' : 'assumed · unverified'}
                {' · breakeven '}{(p.payout.breakeven * 100).toFixed(1)}%
              </Chip>
            ) : <Chip disabled title="payout unavailable from the backend">payout unavailable</Chip>}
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
