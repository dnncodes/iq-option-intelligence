import type { ReactNode } from 'react'
import type { FeedState } from '../api/dashboard'

export function Panel({ title, aside, children, className = '', id, testId }: {
  title?: string
  aside?: ReactNode
  children: ReactNode
  className?: string
  id?: string
  testId?: string
}) {
  return (
    <section className={`panel ${className}`} id={id} data-testid={testId}
      aria-labelledby={title && id ? `${id}-title` : undefined}>
      {(title || aside) && (
        <div className="panel-head">
          {title && <h2 id={id ? `${id}-title` : undefined}>{title}</h2>}
          {aside && <div className="muted small-text">{aside}</div>}
        </div>
      )}
      {children}
    </section>
  )
}

export function Stat({ label, value, note, tone, testId }: {
  label: string
  value: ReactNode
  note: ReactNode
  tone?: 'warn'
  testId?: string
}) {
  return (
    <div className="stat" data-testid={testId}>
      <span className="stat-label">{label}</span>
      <strong className={`stat-value ${tone ?? ''}`}>{value}</strong>
      <span className="stat-note">{note}</span>
    </div>
  )
}

const FEED_LABEL: Record<FeedState, string> = {
  LIVE: 'Live market feed',
  STALE: 'Feed stale',
  NO_DATA: 'No stored data',
}

// The dot is decoration; the text carries the state.
export function FeedBadge({ state, ageSeconds }: { state: FeedState; ageSeconds: number | null }) {
  return (
    <span className="status-group">
      <span className={`badge feed-${state.toLowerCase()}`} data-testid="feed-state">
        <span className="dot" aria-hidden="true" />{FEED_LABEL[state]}
      </span>
      <span className="muted small-text">
        {ageSeconds === null ? 'no bars' : `last bar ${ageSeconds}s ago`}
      </span>
    </span>
  )
}

export function Chip({ children, active = false, disabled = false, title, onClick }: {
  children: ReactNode
  active?: boolean
  disabled?: boolean
  title?: string
  onClick?: () => void
}) {
  return (
    <button type="button" className={`chip ${active ? 'active' : ''}`} aria-pressed={active}
      disabled={disabled} title={title} onClick={onClick}>{children}</button>
  )
}
