import { useState, type ReactNode } from 'react'
import { ApiError } from '../api/client'
import type { Page } from '../api/templates'
import { useLoad, useSession, type Loaded } from '../session'

/** A long list that loads in parts. `load` must keep its identity between renders. */
export function usePages<T>(load: (cursor?: string | null) => Promise<Page<T>>, options?: { stay?: boolean }): {
  items?: T[]
  /** The "Show more" button and its problem, or nothing at the end. */
  more: ReactNode
  /** True when nothing is left to load. */
  whole: boolean
} & Pick<Loaded<T>, 'problem' | 'reload'> {
  const { onSignedOut } = useSession()
  const { data, problem, reload } = useLoad(load, options)
  const [rest, setRest] = useState<Page<T>>()
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState('')
  if (!data) return { more: null, whole: false, problem, reload }
  const next = rest ? rest.next_cursor : data.next_cursor

  async function showMore() {
    setBusy(true)
    setFailed('')
    try {
      const page = await load(next)
      setRest((old) => ({ items: [...(old?.items ?? []), ...page.items], next_cursor: page.next_cursor }))
    } catch (error) {
      const status = error instanceof ApiError ? error.status : undefined
      if (status === 401 && !options?.stay) return onSignedOut()
      setFailed(status === 0 ? "Can't connect. Check your internet, then try again."
        : status === 401 ? "You're signed out. Sign in from a new tab, then try again here."
          : "That didn't load. Please try again.")
    }
    setBusy(false)
  }

  return {
    items: [...data.items, ...(rest?.items ?? [])],
    more: (
      <>
        {failed && <p role="alert">{failed}</p>}
        {next && <button className="button" onClick={showMore} disabled={busy}>{busy ? 'Loading…' : 'Show more'}</button>}
      </>
    ),
    whole: !next,
    reload,
  }
}
