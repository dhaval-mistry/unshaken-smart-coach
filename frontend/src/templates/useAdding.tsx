import { useLayoutEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router'
import type { Exercise } from '../api/templates'
import { About } from '../pages/HowTo'
import { ExercisePicker } from './ExercisePicker'
import { NewExercise } from './NewExercise'

/** `add` opens the exercise search. Show `adding` instead of the screen while it is set. */
export function useAdding(onAdd: (picked: Exercise[]) => void) {
  const navigate = useNavigate()
  const { state } = useLocation() as { state: { picker?: boolean; look?: Exercise } | null }
  const [params, setParams] = useSearchParams()
  const [picked, setPicked] = useState<Exercise[]>([])

  // These two screens keep their own address, so the phone's Back button closes them.
  const show = (step?: string) => {
    if (!step && state?.picker) void navigate(-1)
    else setParams(step ? { add: step } : {}, { replace: params.has('add'), state: params.has('add') ? state : { picker: true } })
  }
  const step = params.get('add')
  const details = step === 'details' ? state?.look : undefined
  const has = (exercise: Exercise) => picked.some(({ id }) => id === exercise.id)
  const pick = (exercise: Exercise) => setPicked(has(exercise) ? picked.filter(({ id }) => id !== exercise.id) : [...picked, exercise])

  // The list stays on the page behind the details, so only the place in it has to come back.
  const place = useRef<{ top: number; row: HTMLElement }>(undefined)
  const look = (exercise: Exercise, row: HTMLElement) => {
    place.current = { top: document.documentElement.scrollTop, row }
    // Kept in the address history, so a refresh shows the details again.
    setParams({ add: 'details' }, { state: { look: exercise } })
  }
  const open = !!details
  useLayoutEffect(() => {
    if (open) {
      document.documentElement.scrollTop = 0
      return
    }
    if (step === 'list' && place.current) {
      document.documentElement.scrollTop = place.current.top
      place.current.row.focus({ preventScroll: true })
    }
    place.current = undefined
  }, [open, step])

  const adding = step === 'new' ? (
    <NewExercise onCancel={() => show('list')} onCreated={(exercise) => { setPicked((old) => [...old, exercise]); show('list') }} />
  ) : step ? (
    <>
      <div hidden={open}>
        <ExercisePicker
          picked={picked}
          onPick={pick}
          onLook={look}
          onCancel={() => { setPicked([]); show() }}
          onNew={() => show('new')}
          onDone={() => { onAdd(picked); setPicked([]); show() }}
        />
      </div>
      {details && (
        <About id={details.id} stay onBack={() => void navigate(-1)}>
          <div className="footer">
            <button className="button primary" onClick={() => { pick(details); void navigate(-1) }}>
              {has(details) ? 'Remove from selection' : 'Select this exercise'}
            </button>
          </div>
        </About>
      )}
    </>
  ) : undefined
  return { adding, add: () => show('list') }
}
