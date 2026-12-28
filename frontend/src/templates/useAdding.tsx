import { useState } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router'
import type { Exercise } from '../api/templates'
import { ExercisePicker } from './ExercisePicker'
import { NewExercise } from './NewExercise'

/** `add` opens the exercise search. Show `adding` instead of the screen while it is set. */
export function useAdding(onAdd: (picked: Exercise[]) => void) {
  const navigate = useNavigate()
  const { state } = useLocation() as { state: { picker?: boolean } | null }
  const [params, setParams] = useSearchParams()
  const [picked, setPicked] = useState<Exercise[]>([])

  // These two screens keep their own address, so the phone's Back button closes them.
  const show = (step?: string) => {
    if (!step && state?.picker) void navigate(-1)
    else setParams(step ? { add: step } : {}, { replace: params.has('add'), state: params.has('add') ? state : { picker: true } })
  }
  const step = params.get('add')
  const adding = step === 'new' ? (
    <NewExercise onCancel={() => show('list')} onCreated={(exercise) => { setPicked((old) => [...old, exercise]); show('list') }} />
  ) : step ? (
    <ExercisePicker
      picked={picked}
      onPick={setPicked}
      onCancel={() => { setPicked([]); show() }}
      onNew={() => show('new')}
      onDone={() => { onAdd(picked); setPicked([]); show() }}
    />
  ) : undefined
  return { adding, add: () => show('list') }
}
