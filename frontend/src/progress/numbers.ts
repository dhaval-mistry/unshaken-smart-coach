/** The numbers a person can track, and how they show in the person's own units. */
import type { Entry, NumberKey } from '../api/progress'
import type { WeightUnit } from '../api/session'

export type LengthUnit = 'in' | 'cm'
export type Units = { preferred_weight_unit: WeightUnit; length_unit: LengthUnit }
export type Kind = 'weight' | 'percent' | 'length'

export const NUMBERS: { key: NumberKey; name: string; kind: Kind }[] = [
  { key: 'weight_kg', name: 'Weight', kind: 'weight' },
  { key: 'body_fat_percent', name: 'Body fat', kind: 'percent' },
  { key: 'muscle_percent', name: 'Muscle', kind: 'percent' },
  { key: 'neck_cm', name: 'Neck', kind: 'length' },
  { key: 'chest_cm', name: 'Chest', kind: 'length' },
  { key: 'bicep_cm', name: 'Bicep', kind: 'length' },
  { key: 'forearm_cm', name: 'Forearm', kind: 'length' },
  { key: 'waist_cm', name: 'Waist', kind: 'length' },
  { key: 'hips_cm', name: 'Hips', kind: 'length' },
  { key: 'thigh_cm', name: 'Thighs', kind: 'length' },
  { key: 'calf_cm', name: 'Calf', kind: 'length' },
]

/** How much one unit is in kg, cm or percent. */
const SIZE = { lb: 0.45359237, kg: 1, in: 2.54, cm: 1, '%': 1 }
/** What the server accepts. */
const MOST = { weight: 700, percent: 100, length: 300 }

const unitOf = (kind: Kind, units: Units) =>
  kind === 'weight' ? units.preferred_weight_unit : kind === 'length' ? units.length_unit : '%'
const round = (value: number, digits: number) => Number(value.toFixed(digits))

/** The plain number in the person's unit, ready to show. Inches keep quarters. */
export function shown(value: number, kind: Kind, units: Units) {
  const unit = unitOf(kind, units)
  return round(value / SIZE[unit], unit === 'in' ? 2 : 1)
}

export function withUnit(value: number, kind: Kind, units: Units) {
  const unit = unitOf(kind, units)
  return `${shown(value, kind, units)}${unit === '%' ? '%' : ` ${unit}`}`
}

/** For a typing box. Empty when there is no number. */
export const asText = (value: number | null | undefined, kind: Kind, units: Units) =>
  value == null ? '' : String(round(value / SIZE[unitOf(kind, units)], 2))

/** Reads a typing box. Null means empty, undefined means it can't be right. */
export function fromText(text: string, kind: Kind, units: Units, saved?: number | null): number | null | undefined {
  const typed = text.trim().replace(',', '.')
  if (!typed) return null
  // An untouched number keeps its exact saved value.
  if (saved != null && typed === asText(saved, kind, units)) return saved
  if (!/^\d{1,4}(\.\d{1,2})?$/.test(typed)) return undefined
  const value = round(Number(typed) * SIZE[unitOf(kind, units)], kind === 'weight' ? 3 : 2)
  return value >= 1 && value <= MOST[kind] ? value : undefined
}

export const RANGES = [
  { name: '1 week', days: 7 }, { name: '2 weeks', days: 14 }, { name: '1 month', days: 30 }, { name: '3 months', days: 90 },
]

/** The day where the person is, such as 2026-12-30. */
export function dayBefore(days = 0) {
  const at = new Date()
  at.setDate(at.getDate() - days)
  return [at.getFullYear(), String(at.getMonth() + 1).padStart(2, '0'), String(at.getDate()).padStart(2, '0')].join('-')
}

export const isDay = (text: string) => /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(Date.parse(text))

export function dayWords(day: string) {
  const sameYear = day.slice(0, 4) === String(new Date().getFullYear())
  return new Date(`${day}T12:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: sameYear ? undefined : 'numeric' })
}

export type Point = { day: string; value: number }

/** The days that have this number, oldest first. */
export const pointsOf = (entries: Entry[], key: NumberKey): Point[] =>
  entries.flatMap((entry) => (entry[key] == null ? [] : [{ day: entry.measured_on, value: entry[key] }]))
