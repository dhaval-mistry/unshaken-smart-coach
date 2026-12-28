import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, ApiError, type Options } from './api/client'
import type { Session } from './api/session'

type Value = {
  session: Session
  /** Saves something. Use this, not `api`, for every change. */
  send: <T>(path: string, options: Options) => Promise<T>
  onSignedOut: () => void
}
const SessionContext = createContext<Value | null>(null)

export function SessionProvider({ session, onSignedOut, children }: {
  session: Session
  onSignedOut: () => void
  children: ReactNode
}) {
  const token = useRef(session.csrf_token)
  useEffect(() => { token.current = session.csrf_token }, [session])

  const send = useCallback(async function send<T>(path: string, options: Options): Promise<T> {
    try {
      return await api<T>(path, { ...options, csrfToken: token.current })
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 403)) throw error
      // Signing in again in another tab replaces the proof this page holds.
      token.current = (await api<Session>('/auth/session')).csrf_token
      return api<T>(path, { ...options, csrfToken: token.current })
    }
  }, [])
  const value = useMemo(() => ({ session, send, onSignedOut }), [session, send, onSignedOut])
  return <SessionContext value={value}>{children}</SessionContext>
}

export function useSession() {
  const value = useContext(SessionContext)
  if (!value) throw new Error('useSession needs a SessionProvider')
  return value
}

/** Plain words for a save that failed. The typed text stays on the screen. */
export function saveProblem(error: unknown, other = "That didn't save. Please try again.") {
  if (error instanceof ApiError) {
    if (error.status === 0) return "Can't connect. Check your internet, then try again."
    if (error.status === 401) return "You're signed out. Sign in from a new tab, then save here again."
  }
  return other
}

export type Loaded<T> = { data?: T; problem?: 'missing' | 'offline' | 'failed' | 'signed-out'; reload: () => void }

/**
 * Loads data for a screen. `load` must keep its identity between renders.
 * Use `stay` inside the editor: opening the sign-in screen would lose typed work.
 */
export function useLoad<T>(load: () => Promise<T>, { stay = false } = {}): Loaded<T> {
  const { onSignedOut } = useSession()
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<{ load: unknown; data?: T; problem?: Loaded<T>['problem'] }>()

  useEffect(() => {
    let current = true
    load().then(
      (data) => { if (current) setResult({ load, data }) },
      (error: unknown) => {
        if (!current) return
        const status = error instanceof ApiError ? error.status : undefined
        if (status === 401 && !stay) return onSignedOut()
        setResult({ load, problem: status === 401 ? 'signed-out' : status === 404 || status === 422 ? 'missing' : status === 0 ? 'offline' : 'failed' })
      },
    )
    return () => { current = false }
  }, [load, attempt, stay, onSignedOut])

  const reload = useCallback(() => { setResult(undefined); setAttempt((n) => n + 1) }, [])
  // An answer to an older question is not shown.
  return result?.load === load ? { data: result.data, problem: result.problem, reload } : { reload }
}
