import { Component, type ErrorInfo, type ReactNode } from 'react'

// A render error in any page would otherwise blank the whole screen. This shows what happened
// and a way back, and keeps the details out of the page: they go to the console only.
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Render error', error, info.componentStack)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <main className="app">
        <p role="alert" className="banner" data-testid="render-error">
          Something went wrong while drawing this page. No data was changed.{' '}
          <button type="button" className="btn small" onClick={() => window.location.reload()}>
            Reload
          </button>
        </p>
      </main>
    )
  }
}
