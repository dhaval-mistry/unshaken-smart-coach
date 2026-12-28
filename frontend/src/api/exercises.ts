import { api } from './client'
import type { Kind } from './templates'
import type { Did } from './workouts'

export type ExerciseDetail = {
  id: string
  name: string
  body_part: string
  measurement_kind: Kind
  source_type: 'custom' | 'provider'
  picture: string | null
  moving_picture: string | null
  steps: string[]
  equipment: string[]
  credit: { name: string; author: string; url: string; license: string; license_url: string } | null
}
export type PastSet = Did & { session_id: string; started_at: string }

export const readExercise = (id: string) => api<ExerciseDetail>(`/exercises/${id}`)

/** The last set of each of the newest three workouts with this exercise. */
export async function readLastTimes(id: string) {
  const { items } = await api<{ items: PastSet[] }>(`/exercises/${id}/performances?limit=50`)
  return items.filter((set, index) => items.findIndex((one) => one.session_id === set.session_id) === index).slice(0, 3)
}
