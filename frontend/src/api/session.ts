import { api, ApiError } from './client'

export type WeightUnit = 'lb' | 'kg'
export type Preferences = { display_name: string; preferred_weight_unit: WeightUnit }
export type Session = Preferences & { csrf_token: string; is_owner: boolean }

export type SignInState =
  | { step: 'signed-out' }
  | { step: 'new'; csrfToken: string }
  | { step: 'signed-in'; session: Session }

/** A 401 only means "not signed in" here. Every other problem is a real error. */
async function orNull<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null
    throw error
  }
}

/** Finishing a first sign-in comes before any older session. */
export async function readSignInState(): Promise<SignInState> {
  const [pending, session] = await Promise.all([
    orNull(api<{ csrf_token: string }>('/auth/onboarding')),
    orNull(api<Session>('/auth/session')),
  ])
  if (pending) return { step: 'new', csrfToken: pending.csrf_token }
  if (session) return { step: 'signed-in', session }
  return { step: 'signed-out' }
}

export const finishSignUp = (csrfToken: string, name: string, unit: WeightUnit) =>
  api('/auth/onboarding', {
    method: 'POST',
    csrfToken,
    body: { display_name: name, preferred_weight_unit: unit },
  })

export const signOut = (csrfToken: string) => api('/auth/logout', { method: 'POST', csrfToken })
