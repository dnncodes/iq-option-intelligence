import type { ReactNode } from 'react'
import { hrefFor, type Route } from '../lib/route'

const PAGES: { route: Route; label: string }[] = [
  { route: 'dashboard', label: 'Dashboard' },
  { route: 'history', label: 'History' },
]

interface Props {
  route: Route
  title: string
  subtitle: string
  status?: ReactNode
  tabs?: ReactNode
  children: ReactNode
}

// Frame shared by both pages: brand, page navigation and a status slot.
export function Shell({ route, title, subtitle, status, tabs, children }: Props) {
  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden="true">IQ</span>
          <div>
            <h1>{title}</h1>
            <p className="muted">{subtitle}</p>
          </div>
        </div>
        {tabs}
        <div className="topbar-end">
          {status}
          <nav aria-label="Pages" className="pages">
            {PAGES.map((p) => (
              <a key={p.route} href={hrefFor(p.route)} className="btn small"
                aria-current={p.route === route ? 'page' : undefined}>{p.label}</a>
            ))}
          </nav>
        </div>
      </header>
      <main className="page">{children}</main>
    </div>
  )
}
