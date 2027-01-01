import { api } from './client'
import type { WeightUnit } from './session'

export type Kind = 'reps' | 'duration' | 'duration_distance'
export type TemplateSummary = {
  id: string
  name: string
  version: number
  exercise_count: number
  template_type: 'personal' | 'sample'
}
/** Weight and distance arrive as text so no digits are lost. */
export type Target = {
  set_number: number
  target_reps: number | null
  target_duration_seconds: number | null
  target_distance_meters: string | null
  suggested_weight: string | null
  weight_unit: WeightUnit | null
  rest_seconds: number
}
export type Entry = { exercise_id: string; name: string; picture?: string | null; measurement_kind: Kind; position: number; sets: Target[] }
export type Template = TemplateSummary & { exercises: Entry[] }
export type NewPlan = { name: string; exercises: { exercise_id: string; position: number; sets: Target[] }[] }

export type Exercise = {
  id: string
  name: string
  body_part_id: number
  measurement_kind: Kind
  source_type: 'custom' | 'provider'
  /** Missing on one you just made. */
  picture?: string | null
}
export type Choice = { id: number; name: string }
export type Page<T> = { items: T[]; next_cursor: string | null }

export async function listTemplates() {
  const all: TemplateSummary[] = []
  let cursor: string | null = null
  do {
    const query: string = cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''
    const page: Page<TemplateSummary> = await api(`/workout-templates?limit=100${query}`)
    all.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return all
}
/** The own template to do next, or null without any. */
export const readNext = () => api<{ template: TemplateSummary | null; last_done_at: string | null }>('/workout-templates/next')
export const readTemplate = (id: string) => api<Template>(`/workout-templates/${id}`)

export function findExercises(text: string, cursor?: string | null) {
  const query = new URLSearchParams({ limit: '50' })
  if (text.trim()) query.set('q', text.trim())
  if (cursor) query.set('cursor', cursor)
  return api<Page<Exercise>>(`/exercises?${query}`)
}
export const listBodyParts = async () => (await api<{ items: Choice[] }>('/body-parts')).items
export const listCategories = async () => (await api<{ items: Choice[] }>('/exercise-categories')).items
