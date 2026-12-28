/** Light or dark. This device remembers the choice. */
export type Look = 'device' | 'light' | 'dark'

const KEY = 'unshaken-look'
const BAR = { light: '#f4f7fe', dark: '#0d1424' }

export function readLook(): Look {
  try {
    const kept = localStorage.getItem(KEY)
    return kept === 'light' || kept === 'dark' ? kept : 'device'
  } catch {
    return 'device'
  }
}

/** The look in use now, also when the browser refused to remember it. */
export const shownLook = () => (document.documentElement.dataset.look ?? 'device') as Look

/** Colors the page, and the phone's bar above it. */
export function showLook(look: Look) {
  document.documentElement.dataset.look = look
  for (const own of ['light', 'dark'] as const) {
    document.querySelector(`meta[name="theme-color"][media*="${own}"]`)?.setAttribute('content', BAR[look === 'device' ? own : look])
  }
}

export function keepLook(look: Look) {
  try {
    localStorage.setItem(KEY, look)
  } catch {
    // Private windows can refuse. Then the choice lasts until the page closes.
  }
  showLook(look)
}
