import { api, ApiError } from './client'
import type { WeightUnit } from './session'
import type { Kind, Page } from './templates'

/** What was done in one set. Weight and distance can arrive as text or as a number. */
export type Did = {
  actual_reps: number | null
  actual_duration_seconds: number | null
  actual_distance_meters: string | number | null
  actual_weight: string | number | null
  weight_unit: WeightUnit | null
}
export type WorkoutSet = Did & {
  id: string
  set_number: number
  target_reps_snapshot: number | null
  target_duration_seconds_snapshot: number | null
  target_distance_meters_snapshot: number | null
  suggested_weight_snapshot: number | null
  suggested_weight_unit_snapshot: WeightUnit | null
  status: 'pending' | 'completed'
  rest_seconds: number
  rest_started_at: string | null
}
export type WorkoutEntry = {
  id: string
  exercise_id: string | null
  position: number
  name_snapshot: string
  picture?: string | null
  measurement_kind_snapshot: Kind
  sets: WorkoutSet[]
}
export type Workout = {
  id: string
  source_template_id: string | null
  source_template_version: number | null
  name_snapshot: string
  started_at: string
  exercises: WorkoutEntry[]
}

/** The workout in progress, or null. */
export async function readWorkout() {
  try {
    return await api<Workout>('/workout-sessions/active')
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

/** Pounds and kilograms are added up apart. */
export type TotalWeight = { weight: string | number; unit: WeightUnit }[]
type Finished = { finished_at: string; total_weight: TotalWeight }
export type PastSummary = Pick<Workout, 'id' | 'name_snapshot' | 'started_at'> & Finished & {
  exercises: { name_snapshot: string; set_count: number; best_set: Did }[]
}
export type PastWorkout = Workout & Finished

/** Finished workouts, newest first. */
export const listPast = (cursor?: string | null) =>
  api<Page<PastSummary>>(`/workout-history?limit=50${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`)
export const readPast = (id: string) => api<PastWorkout>(`/workout-history/${id}`)

/** The last set done of this exercise in an earlier workout. */
export const readLast = async (exerciseId: string) =>
  (await api<{ items: Did[] }>(`/exercises/${exerciseId}/performances?limit=1`)).items[0] ?? null
