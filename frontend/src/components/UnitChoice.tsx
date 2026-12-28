import type { WeightUnit } from '../api/session'

export function UnitChoice({ unit, onChange }: { unit: WeightUnit; onChange: (unit: WeightUnit) => void }) {
  return (
    <fieldset>
      <legend>Weight in</legend>
      <label><input type="radio" name="unit" checked={unit === 'lb'} onChange={() => onChange('lb')} />Pounds (lb)</label>
      <label><input type="radio" name="unit" checked={unit === 'kg'} onChange={() => onChange('kg')} />Kilograms (kg)</label>
    </fieldset>
  )
}
