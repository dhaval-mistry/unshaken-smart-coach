import type { Units } from '../progress/numbers'
import { api } from './client'

export type NumberKey =
  | 'weight_kg' | 'body_fat_percent' | 'muscle_percent'
  | 'neck_cm' | 'chest_cm' | 'bicep_cm' | 'forearm_cm' | 'waist_cm' | 'hips_cm' | 'thigh_cm' | 'calf_cm'
export type Numbers = Partial<Record<NumberKey, number | null>>
/** One saved day, such as 2026-12-30. */
export type Entry = Numbers & { measured_on: string }
export type MyBody = Units & { height_cm: number | null; target_weight_kg: number | null }

/** Everything comes at once, always in kg and cm, oldest day first. */
export const readProgress = () => api<{ my_body: MyBody; entries: Entry[] }>('/progress')
