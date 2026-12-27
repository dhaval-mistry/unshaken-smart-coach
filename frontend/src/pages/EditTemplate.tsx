import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useBlocker, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { ApiError } from '../api/client'
import { readTemplate, type Exercise, type Template } from '../api/templates'
import { Ask } from '../components/Ask'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { saveProblem, useLoad, useSession } from '../session'
import { EntryEditor } from '../templates/EntryEditor'
import { ExercisePicker } from '../templates/ExercisePicker'
import { NewExercise } from '../templates/NewExercise'
import { isChanged, newEntry, PlanProblem, toDraft, toPlan, type EntryDraft } from '../templates/plan'

export function EditTemplate() {
  const { id } = useParams()
  return <div className="app editor">{id ? <Existing key={id} id={id} /> : <Editor key="new" />}</div>
}

function Existing({ id }: { id: string }) {
  const { data, problem, reload } = useLoad(useCallback(() => readTemplate(id), [id]))
  if (data?.template_type === 'personal') return <Editor template={data} onReload={reload} />
  return (
    <main>
      <div className="bar"><Link to="/" className="text-button"><Icon name="back" />Workouts</Link></div>
      <Status problem={data ? 'missing' : problem} reload={reload} missing="This template can't be edited." />
    </main>
  )
}

function Editor({ template, onReload }: { template?: Template; onReload?: () => void }) {
  const { session, send } = useSession()
  const unit = session.preferred_weight_unit
  const navigate = useNavigate()
  const { state } = useLocation() as { state: { from?: string; picker?: boolean } | null }
  const [params, setParams] = useSearchParams()
  const [start] = useState(() => toDraft(template?.name ?? '', template?.exercises ?? [], unit))
  const [draft, setDraft] = useState(start)
  const [open, setOpen] = useState<number>()
  const [picked, setPicked] = useState<Exercise[]>([])
  const [problem, setProblem] = useState('')
  const [stale, setStale] = useState(false)
  const [busy, setBusy] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const home = template ? `/templates/${template.id}` : '/'

  // Leaving by mistake must not lose typed work.
  const done = useRef(false)
  const here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => { here.current = false }
  }, [])
  const changed = isChanged(start, draft)
  const blocker = useBlocker(({ currentLocation, nextLocation }) =>
    changed && !done.current && currentLocation.pathname !== nextLocation.pathname)
  useEffect(() => {
    if (!changed) return
    const warn = (event: BeforeUnloadEvent) => { if (!done.current) event.preventDefault() }
    addEventListener('beforeunload', warn)
    return () => removeEventListener('beforeunload', warn)
  }, [changed])

  /** Goes back when that is where we came from, so Back never reopens an old form. */
  const goTo = (path: string) => void (state?.from === path ? navigate(-1) : navigate(path, { replace: true }))
  function finish(path: string) {
    // Someone who already left during a slow save stays where they are.
    if (!here.current) return
    done.current = true
    goTo(path)
  }

  async function save() {
    setProblem('')
    try {
      const plan = toPlan(draft, unit)
      setBusy(true)
      const saved = template
        ? await send<{ id: string }>(`/workout-templates/${template.id}`, { method: 'PUT', body: { ...plan, expected_version: template.version } })
        : await send<{ id: string }>('/workout-templates', { method: 'POST', body: plan })
      finish(`/templates/${saved.id}`)
    } catch (error) {
      setBusy(false)
      if (error instanceof PlanProblem) {
        if (error.entryKey) setOpen(error.entryKey)
        return setProblem(error.message)
      }
      if (error instanceof ApiError && error.status === 409) return setStale(true)
      if (error instanceof ApiError && error.status === 404) return setProblem("This template, or one of its exercises, isn't here any more.")
      setProblem(saveProblem(error))
    }
  }

  async function remove() {
    setProblem('')
    setBusy(true)
    try {
      await send(`/workout-templates/${template!.id}`, { method: 'DELETE' })
      finish('/')
    } catch (error) {
      // Already deleted, for example in another tab.
      if (error instanceof ApiError && error.status === 404) return finish('/')
      setBusy(false)
      setProblem(saveProblem(error))
    }
  }

  const change = (entry: EntryDraft) =>
    setDraft((old) => ({ ...old, entries: old.entries.map((other) => (other.key === entry.key ? entry : other)) }))
  const drop = (key: number) =>
    setDraft((old) => ({ ...old, entries: old.entries.filter((entry) => entry.key !== key) }))
  const moveUp = (index: number) => setDraft((old) => {
    const entries = [...old.entries]
    entries.splice(index - 1, 0, ...entries.splice(index, 1))
    return { ...old, entries }
  })

  // These two screens keep their own address, so the phone's Back button closes them.
  const show = (step?: string) => {
    if (!step && state?.picker) void navigate(-1)
    else setParams(step ? { add: step } : {}, { replace: params.has('add'), state: params.has('add') ? state : { picker: true } })
  }
  const step = params.get('add')
  if (step === 'new') {
    return <NewExercise onCancel={() => show('list')} onCreated={(exercise) => { setPicked((old) => [...old, exercise]); show('list') }} />
  }
  if (step) {
    return (
      <ExercisePicker
        picked={picked}
        onPick={setPicked}
        onCancel={() => { setPicked([]); show() }}
        onNew={() => show('new')}
        onDone={() => {
          const added = picked.map((exercise) => newEntry(exercise, unit))
          setDraft((old) => ({ ...old, entries: [...old.entries, ...added] }))
          setOpen(added[0]?.key)
          setPicked([])
          show()
        }}
      />
    )
  }

  return (
    <main>
      {/* A change made while saving would be lost, so wait for the answer. */}
      <div className="stack" inert={busy}>
        <div className="bar">
          <button className="text-button" onClick={() => goTo(home)}>Cancel</button>
          <button className="text-button" onClick={save} disabled={busy}>{busy && !deleting ? 'Saving…' : 'Save'}</button>
          {problem && !deleting && <p role="alert">{problem}</p>}
        </div>
        <h1 className="hidden">{template ? 'Edit template' : 'New template'}</h1>
        <label className="field">Template name
          <input value={draft.name} maxLength={150} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
        </label>
        {draft.entries.length > 0 && (
          <ul className="rows">
            {draft.entries.map((entry, index) => (
              <EntryEditor
                key={entry.key}
                entry={entry}
                unit={unit}
                open={open === entry.key}
                onToggle={() => setOpen(open === entry.key ? undefined : entry.key)}
                onChange={change}
                onRemove={() => drop(entry.key)}
                onMoveUp={index > 0 ? () => moveUp(index) : undefined}
              />
            ))}
          </ul>
        )}
        <button className="button" onClick={() => show('list')}>Add exercises</button>
        {template && <button className="text-button danger" onClick={() => { setProblem(''); setDeleting(true) }}>Delete template</button>}
      </div>

      {deleting && (
        <Ask title="Delete this template?" note="Your past workouts stay." yes={busy ? 'Deleting…' : 'Delete'} no="Keep it"
          busy={busy} problem={problem} onYes={remove} onNo={() => { setProblem(''); setDeleting(false) }} />
      )}
      {stale && (
        <Ask title="This template changed somewhere else" note="Load the newer one to edit it. Your changes here will be lost."
          yes="Load newer" no="Keep looking" onYes={() => onReload?.()} onNo={() => setStale(false)} />
      )}
      {blocker.state === 'blocked' && (
        <Ask title="Leave without saving?" yes="Leave" no="Keep editing" onYes={() => blocker.proceed()} onNo={() => blocker.reset()} />
      )}
    </main>
  )
}
