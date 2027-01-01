import { cleanup, configure } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'

// A busy computer can need more than the usual second to show something.
configure({ asyncUtilTimeout: 4000 })
vi.setConfig({ testTimeout: 15_000 })

beforeEach(() => setWidth('phone'))
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  localStorage.clear()
  Reflect.deleteProperty(navigator, 'clipboard')
  Reflect.deleteProperty(navigator, 'vibrate')
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/** The test browser has no real size, so say which one it is. */
export function setWidth(size: 'phone' | 'wide') {
  vi.stubGlobal('matchMedia', () => ({ matches: size === 'wide', addEventListener() {}, removeEventListener() {} }))
}
/** It has no clipboard either. Without one, the app acts like a browser that refuses. */
export function setClipboard() {
  const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue()
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
  return writeText
}
// Nor can it open a real dialog.
HTMLDialogElement.prototype.showModal ??= function showModal(this: HTMLDialogElement) { this.open = true }
