import { useRef, useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useParams } from 'react-router'
import { ApiError } from '../api/client'
import { readProgress, type Entry, type MyBody, type NumberKey, type Numbers } from '../api/progress'
import { Ask } from '../components/Ask'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { Body } from '../progress/Body'
import { asText, dayBefore, dayWords, fromText, isDay, NUMBERS } from '../progress/numbers'
import { saveProblem, useLoad, useSession } from '../session'

/** Another device removed the rest of the day while this page was open. */
class NothingLeft extends Error {}

/** Adds a day, or changes the day in the address. */
export function AddNumbers() {
  const { day } = useParams()
  const { data, problem, reload } = useLoad(readProgress)
  if (day && !isDay(day)) return <Navigate to="/progress" replace />
  return (
    <section className="page library">
      <div className="bar"><Link to="/progress" className="text-button"><Icon name="back" />Progress</Link></div>
      <h1>{day ? dayWords(day) : 'Add numbers'}</h1>
      {data ? <Form key={day ?? 'new'} day={day} entries={data.entries} myBody={data.my_body} /> : <Status problem={problem} reload={reload} />}
    </section>
  )
}

function Form({ day: fixed, entries, myBody }: { day?: string; entries: Entry[]; myBody: MyBody }) {
  const { send } = useSession()
  const navigate = useNavigate()
  const [day, setDay] = useState(fixed ?? dayBefore())
  // Only what was typed here. Everything else shows what is saved for the day.
  const [typed, setTyped] = useState<Partial<Record<NumberKey, string>>>({})
  const [kept, setKept] = useState<NumberKey[]>([])
  const [chosen, setChosen] = useState<NumberKey>()
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const boxes = useRef<Partial<Record<NumberKey, HTMLInputElement | null>>>({})
  const savedOn = (list: Entry[], on: string) => list.find((entry) => entry.measured_on === on)
  const saved = savedOn(entries, day)

  function changeDay(next: string) {
    const there = savedOn(entries, next)
    const written = NUMBERS.filter(({ key }) => typed[key]?.trim())
    setDay(next)
    // Typed numbers come along, but never replace or empty what the other day already has.
    setTyped(Object.fromEntries(written.filter(({ key }) => there?.[key] == null).map(({ key }) => [key, typed[key]])))
    setKept(written.filter(({ key }) => there?.[key] != null).map(({ key }) => key))
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    // An opened day can be tomorrow here, after a flight west.
    if (!fixed && (!isDay(day) || day > dayBefore())) return setProblem('Please choose today or an earlier day.')
    const changes: Numbers = {}
    for (const { key, name, kind } of NUMBERS) {
      const text = typed[key]
      // A box that was empty and still is changes nothing.
      if (text === undefined || (!text.trim() && saved?.[key] == null)) continue
      const value = fromText(text, kind, myBody, saved?.[key])
      if (value === undefined) {
        setProblem(`Please check ${name.toLowerCase()}. Use a number such as 36 or 36.5.`)
        return boxes.current[key]?.focus()
      }
      changes[key] = value
    }
    if (!NUMBERS.some(({ key }) => (key in changes ? changes[key] : saved?.[key]) != null)) return setProblem('Fill in at least one number.')
    await run(async () => {
      // Saving replaces the whole day, so first get what another device may have added.
      const now = savedOn((await readProgress()).entries, day)
      const body = Object.fromEntries(NUMBERS.map(({ key }) => [key, key in changes ? changes[key] : now?.[key] ?? null]))
      if (Object.values(body).every((value) => value === null)) {
        throw new NothingLeft(now ? 'Fill in at least one number.' : 'This day was deleted on another device. To add it again, type its numbers again.')
      }
      await send(`/progress/entries/${day}`, { method: 'PUT', body })
    })
  }

  const remove = () => run(() => send(`/progress/entries/${day}`, { method: 'DELETE' }).catch((error: unknown) => {
    // Already gone, for example deleted on another device.
    if (!(error instanceof ApiError && error.status === 404)) throw error
  }))

  async function run(work: () => Promise<unknown>) {
    setBusy(true)
    setProblem('')
    try {
      await work()
      void navigate('/progress')
    } catch (error) {
      setProblem(error instanceof NothingLeft ? error.message : saveProblem(error))
      setBusy(false)
    }
  }

  const box = ({ key, name, kind }: (typeof NUMBERS)[number], label: string) => (
    <label key={key} className={`measure ${key === chosen ? 'chosen' : ''}`}>{label}
      <input
        ref={(input) => { boxes.current[key] = input }}
        aria-label={kind === 'length' ? `${name} (${length})` : undefined}
        inputMode="decimal" autoComplete="off" maxLength={8}
        value={typed[key] ?? asText(saved?.[key], kind, myBody)}
        onFocus={() => setChosen(kind === 'length' ? key : undefined)}
        onChange={(event) => { const text = event.target.value; setTyped((before) => ({ ...before, [key]: text })) }}
      />
    </label>
  )
  // Typing over a kept number replaces it, so it is no longer named.
  const keptNames = NUMBERS.filter(({ key }) => kept.includes(key) && typed[key] === undefined).map(({ name }) => name.toLowerCase()).join(', ')
  const length = myBody.length_unit === 'in' ? 'inches' : 'cm'
  const labels = { weight: `(${myBody.preferred_weight_unit})`, percent: '(%)', length: '' }

  return (
    <>
      <form className="stack" onSubmit={save} noValidate>
        <div className="stack" inert={busy}>
          {!fixed && (
            <label className="field">Date
              <input type="date" value={day} max={dayBefore()} onChange={(event) => changeDay(event.target.value)} />
            </label>
          )}
          {!fixed && saved && <p role="status" className="muted small">You already have numbers for this day. Saving updates them.{keptNames && ` We kept its ${keptNames}, not what you typed.`}</p>}
          <div>{NUMBERS.filter(({ kind }) => kind !== 'length').map((number) => box(number, `${number.name} ${labels[number.kind]}`))}</div>
          <fieldset className="measures">
            <legend>Measurements ({length})</legend>
            <Body chosen={chosen} onChoose={(part) => boxes.current[part]?.focus()} />
            <div>{NUMBERS.filter(({ kind }) => kind === 'length').map((number) => box(number, number.name))}</div>
          </fieldset>
        </div>
        <p className="muted small">Nothing is required. Fill in only what you know.</p>
        {problem && !asking && <p role="alert">{problem}</p>}
        <button className="button primary" disabled={busy}>Save</button>
        {saved && <button type="button" className="text-button danger" disabled={busy} onClick={() => { setProblem(''); setAsking(true) }}>Delete this day</button>}
      </form>
      {/* Outside the form, so its buttons never save. */}
      {asking && (
        <Ask
          title={`Delete ${dayWords(day)}?`} note="All numbers of this day are deleted for good."
          yes="Delete" no="Keep" busy={busy} problem={problem}
          onYes={remove} onNo={() => { setProblem(''); setAsking(false) }}
        />
      )}
    </>
  )
}
