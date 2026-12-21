import type { Dashboard, Expiration } from '../api/dashboard'
import type { Instrument } from '../api/instruments'
import { NO_VALUE } from '../lib/format'
import { mostActive } from '../lib/watch'
import { displaySymbol } from '../lib/symbol'
import { Panel } from '../ui/parts'

interface Props {
  data: Dashboard
  assets: Instrument[]
  expiration: Expiration
  selected: number
  onSelect: (id: number) => void
}

// Five cards in the layout of the design's "Top 5 by payout" row. Payouts are not verified, so the
// cards are not a payout ranking: they list the most active assets of the last scan, show the
// payout as unavailable, and say that no validation has been run for them.
export function Watchlist({ data, assets, expiration, selected, onSelect }: Props) {
  const items = mostActive(assets)
  return (
    <Panel title="Most active assets" testId="opportunities"
      aside="Not a payout ranking: payouts are not verified. No validated win rate is shown.">
      {items.length === 0 ? (
        <p className="muted">No scanned asset is available. {data.top_opportunities.reason}.</p>
      ) : (
        <ul className="watch">
          {items.map((a) => (
            <li key={a.instrument_id} className="asset-card">
              <div className="asset-top">
                <strong>{displaySymbol(a.canonical_symbol)}</strong>
                <span className="muted small-text">{a.category.toLowerCase()}</span>
              </div>
              <p className="asset-payout" title="Payouts are not verified">
                {NO_VALUE} <span className="muted small-text">payout unavailable</span>
              </p>
              <p className="muted small-text">
                {a.last_distinct_closes} distinct closes · validation: not run · exp {expiration}
              </p>
              <button type="button" className="btn view" aria-pressed={a.instrument_id === selected}
                onClick={() => onSelect(a.instrument_id)}>View analysis</button>
            </li>
          ))}
        </ul>
      )}
      <p className="muted small-text">{data.top_opportunities.reason}.</p>
    </Panel>
  )
}
