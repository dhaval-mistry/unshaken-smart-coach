import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { readProgress, type MyBody as Saved } from '../api/progress'
import type { WeightUnit } from '../api/session'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { UnitChoice } from '../components/UnitChoice'
import { asText, fromText, type LengthUnit, type Units } from '../progress/numbers'
import { saveProblem, useLoad, useSession } from '../session'

export function MyBody({ onSaved }: { onSaved: (unit: WeightUnit) => void }) {
  const { data, problem, reload } = useLoad(readProgress)
  return (
    <section className="page library">
      <div className="bar"><Link to="/progress" className="text-button"><Icon name="back" />Progress</Link></div>
      <h1>My body</h1>
      {data ? <Form saved={data.my_body} onSaved={onSaved} /> : <Status problem={problem} reload={reload} />}
    </section>
  )
}

/** Feet hold whole numbers, inches hold the rest. */
function heightText(cm: number | null, unit: LengthUnit) {
  if (cm === null) return { big: '', small: '' }
  if (unit === 'cm') return { big: String(cm), small: '' }
  const inches = Math.round((cm / 2.54) * 10) / 10
  const feet = Math.floor(inches / 12)
  return { big: String(feet), small: String(Number((inches - feet * 12).toFixed(1))) }
}

/** Null means empty, undefined means it can't be right. */
function readHeight(typed: { big: string; small: string }, unit: LengthUnit, saved: number | null): number | null | undefined {
  // The inches box is not there for cm.
  const { big, small } = unit === 'cm' ? { big: typed.big, small: '' } : typed
  if (!big.trim() && !small.trim()) return null
  const before = heightText(saved, unit)
  if (saved !== null && big.trim() === before.big && small.trim() === before.small) return saved
  const [first, second] = [big, small].map((text) => text.trim().replace(',', '.') || '0') as [string, string]
  if (![first, second].every((text) => /^\d{1,3}(\.\d{1,2})?$/.test(text))) return undefined
  if (unit === 'in' && (first.includes('.') || Number(second) >= 12)) return undefined
  const cm = Number((unit === 'cm' ? Number(first) : (Number(first) * 12 + Number(second)) * 2.54).toFixed(2))
  return cm >= 50 && cm <= 300 ? cm : undefined
}

function Form({ saved, onSaved }: { saved: Saved; onSaved: (unit: WeightUnit) => void }) {
  const { send } = useSession()
  const navigate = useNavigate()
  const [units, setUnits] = useState<Units>({ preferred_weight_unit: saved.preferred_weight_unit, length_unit: saved.length_unit })
  // What the boxes started from, in cm and kg, so switching units back and forth never changes a number.
  const [exact, setExact] = useState({ height: saved.height_cm, target: saved.target_weight_kg })
  const [height, setHeight] = useState(heightText(saved.height_cm, saved.length_unit))
  const [target, setTarget] = useState(asText(saved.target_weight_kg, 'weight', saved))
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')

  function measureIn(unit: LengthUnit) {
    const cm = readHeight(height, units.length_unit, exact.height)
    setUnits({ ...units, length_unit: unit })
    // Something unreadable stays as typed, to be fixed before saving.
    if (cm === undefined) return
    setExact({ ...exact, height: cm })
    setHeight(heightText(cm, unit))
  }
  function weighIn(unit: WeightUnit) {
    const next = { ...units, preferred_weight_unit: unit }
    const kg = fromText(target, 'weight', units, exact.target)
    setUnits(next)
    if (kg === undefined) return
    setExact({ ...exact, target: kg })
    setTarget(asText(kg, 'weight', next))
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    const height_cm = readHeight(height, units.length_unit, exact.height)
    const target_weight_kg = fromText(target, 'weight', units, exact.target)
    if (height_cm === undefined) return setProblem('Please check your height.')
    if (target_weight_kg === undefined) return setProblem('Please check your target weight.')
    setBusy(true)
    setProblem('')
    try {
      await send('/progress/my-body', { method: 'PUT', body: { ...units, height_cm, target_weight_kg } })
      onSaved(units.preferred_weight_unit)
      void navigate('/progress')
    } catch (error) {
      setProblem(saveProblem(error))
      setBusy(false)
    }
  }

  const inches = units.length_unit === 'in'
  return (
    <form className="stack" onSubmit={save} noValidate>
      <div className="stack" inert={busy}>
        <UnitChoice unit={units.preferred_weight_unit} onChange={weighIn} />
        <fieldset>
          <legend>Measure in</legend>
          <label><input type="radio" name="length" checked={inches} onChange={() => measureIn('in')} />Inches</label>
          <label><input type="radio" name="length" checked={!inches} onChange={() => measureIn('cm')} />Centimeters (cm)</label>
        </fieldset>
        <div className="height">
          <label className="field">{inches ? 'Height (feet)' : 'Height (cm)'}
            <input inputMode="decimal" autoComplete="off" maxLength={6} value={height.big} onChange={(event) => setHeight({ ...height, big: event.target.value })} />
          </label>
          {inches && (
            <label className="field">Height (inches)
              <input inputMode="decimal" autoComplete="off" maxLength={5} value={height.small} onChange={(event) => setHeight({ ...height, small: event.target.value })} />
            </label>
          )}
        </div>
        <label className="field">Target weight ({units.preferred_weight_unit})
          <input inputMode="decimal" autoComplete="off" maxLength={8} value={target} onChange={(event) => setTarget(event.target.value)} />
        </label>
      </div>
      <p className="muted small">Pounds or kilograms also changes in your Profile. Your saved numbers stay correct.</p>
      {problem && <p role="alert">{problem}</p>}
      <button className="button primary" disabled={busy}>Save</button>
    </form>
  )
}
