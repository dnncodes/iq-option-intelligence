import type { Dashboard } from '../api/dashboard'

const LABEL: Record<Dashboard['feed']['state'], string> = {
  LIVE: 'Live market feed',
  STALE: 'Feed stale',
  NO_DATA: 'No stored data',
}

export function Header({ data }: { data: Dashboard }) {
  const { feed } = data
  return (
    <header className="dash-header">
      <div>
        <h1>IQ Option AI Trading Intelligence</h1>
        <p className="tagline">Signal generation only. No order execution.</p>
      </div>
      <div className="status-group">
        <span className={`badge feed-${feed.state.toLowerCase()}`} data-testid="feed-state">
          {LABEL[feed.state]}
        </span>
        <span className="muted">
          {feed.age_seconds === null ? 'no bars' : `last bar ${feed.age_seconds}s ago`}
        </span>
        <span className="muted">server time {new Date(data.generated_at).toLocaleTimeString()}</span>
      </div>
      {feed.state === 'STALE' && (
        <p role="alert" className="banner" data-testid="stale-banner">
          The last bar is {feed.age_seconds}s old (limit {feed.stale_after_seconds}s). The recorder
          may be stopped. Signals below use the stored data only and may be out of date.
        </p>
      )}
    </header>
  )
}
