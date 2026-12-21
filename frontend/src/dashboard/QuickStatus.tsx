import type { FeedState } from '../api/dashboard'
import { hrefFor } from '../lib/route'

const FEED_TEXT: Record<FeedState, string> = {
  LIVE: 'live', STALE: 'stale', NO_DATA: 'not connected',
}

// The design's row of shortcuts, limited to ones that lead somewhere real. The paper account is
// shown as not built rather than as a link to nothing.
export function QuickStatus({ feed }: { feed: FeedState }) {
  return (
    <div className="quick" role="group" aria-label="Shortcuts">
      <a className="btn" href={hrefFor('history')}>Signal history</a>
      <button type="button" className="btn" disabled title="Not built: no paper trades exist.">
        Paper account (not built)
      </button>
      <span className="btn static" role="status">Live feed ({FEED_TEXT[feed]})</span>
    </div>
  )
}
