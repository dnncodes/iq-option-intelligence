import type { FeedState } from '../api/dashboard'
import { hrefFor } from '../lib/route'

const FEED_TEXT: Record<FeedState, string> = {
  LIVE: 'live', STALE: 'stale', NO_DATA: 'not connected',
}

// The design's row of shortcuts, limited to ones that lead somewhere real.
export function QuickStatus({ feed }: { feed: FeedState }) {
  return (
    <div className="quick" role="group" aria-label="Shortcuts">
      <a className="btn" href={hrefFor('history')}>Signal history</a>
      <a className="btn" href={hrefFor('history')}>Paper account</a>
      <span className="btn static" role="status">Live feed ({FEED_TEXT[feed]})</span>
    </div>
  )
}
