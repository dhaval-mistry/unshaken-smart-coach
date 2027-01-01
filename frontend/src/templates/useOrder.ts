import { useRef, useState } from 'react'
import { ApiError } from '../api/client'
import type { TemplateSummary } from '../api/templates'
import { saveProblem, useSession } from '../session'

/** The person's own order of their templates. Each move is saved at once, one after another. */
export function useOrder(loaded: TemplateSummary[], reload: () => void, onSaved: () => void) {
  const { send } = useSession()
  const [moved, setMoved] = useState<TemplateSummary[]>()
  const [problem, setProblem] = useState('')
  const saved = useRef(loaded)
  const wanted = useRef<TemplateSummary[]>(undefined)
  const own = moved ?? loaded

  async function move(from: number, to: number) {
    const next = own.filter((_, index) => index !== from)
    next.splice(to, 0, own[from]!)
    if (!moved) saved.current = loaded
    setMoved(next)
    setProblem('')
    const saving = !!wanted.current
    wanted.current = next
    if (saving) return
    try {
      // A move made during a save is sent after it. Only the newest order matters.
      while (saved.current !== wanted.current) {
        const order: TemplateSummary[] = wanted.current
        await send('/workout-templates/order', { method: 'PUT', body: { template_ids: order.map(({ id }) => id) } })
        saved.current = order
      }
      onSaved()
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        setProblem('Your templates changed somewhere else. This is the newest list.')
        setMoved(undefined)
        reload()
      } else {
        setProblem(`The new order wasn't saved. ${saveProblem(error, 'Please try again.')}`)
        setMoved(saved.current)
      }
    }
    wanted.current = undefined
  }
  return { own, move, problem }
}
