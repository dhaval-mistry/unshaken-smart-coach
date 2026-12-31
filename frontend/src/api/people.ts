import { api } from './client'

export type Person = {
  display_name: string
  /** Empty until the next sign-in of someone who joined before emails were kept. */
  email: string | null
  joined_at: string
  last_sign_in_at: string | null
  is_you: boolean
}

/** Only the owner gets an answer. */
export const listPeople = () => api<{ items: Person[] }>('/people')
