import { useSyncExternalStore } from 'react'

const WIDE = '(min-width: 900px)'
function watchWidth(changed: () => void) {
  const query = matchMedia(WIDE)
  query.addEventListener('change', changed)
  return () => query.removeEventListener('change', changed)
}

/** True when a list and its details fit side by side. */
export const useWide = () => useSyncExternalStore(watchWidth, () => matchMedia(WIDE).matches)
