import type { Loaded } from '../session'

const WORDS = {
  offline: "Can't connect. Check your internet.",
  failed: "Something went wrong. It's our side, not yours.",
  'signed-out': "You're signed out. Sign in from a new tab, then try again here.",
}

/** The loading and error words every screen shares. */
export function Status({ problem, reload, missing = "This isn't here any more." }: Pick<Loaded<unknown>, 'problem' | 'reload'> & { missing?: string }) {
  if (!problem) return <p role="status" className="muted">Loading…</p>
  if (problem === 'missing') return <p role="alert">{missing}</p>
  return (
    <div className="stack narrow">
      <p role="alert">{WORDS[problem]}</p>
      <button className="button" onClick={reload}>Try again</button>
    </div>
  )
}
