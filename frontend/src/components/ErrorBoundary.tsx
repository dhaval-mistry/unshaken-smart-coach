import { Component, type ReactNode } from 'react'
import { recordError } from '../telemetry'

/** Shows a plain message instead of a blank page when a screen breaks. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false }

  static getDerivedStateFromError() {
    return { broken: true }
  }

  componentDidCatch(error: unknown) {
    recordError(error)
  }

  render() {
    if (!this.state.broken) return this.props.children
    return (
      <main className="gate">
        <div className="stack">
          <h1>Something went wrong</h1>
          <p className="muted">Anything you already saved is safe.</p>
          <button className="button primary" onClick={() => location.reload()}>Reload</button>
        </div>
      </main>
    )
  }
}
