import { act, render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { Rest } from './Clock'

test('a tick that comes a moment too early does not stop the clock at 0:01', () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  // The time at each look: two at the start, one just before the end, then the end.
  const times = [0, 0, 999]
  vi.spyOn(Date, 'now').mockImplementation(() => times.shift() ?? 1000)
  render(<Rest rest={{ from: 0, seconds: 1 }} next="Next: set 2" onSkip={() => {}} />)
  expect(screen.getByRole('timer').textContent).toBe('0:01')
  act(() => { vi.advanceTimersByTime(2000) })
  expect(screen.getByRole('timer').textContent).toBe('0:00')
  expect(screen.getByText('Rest done')).toBeTruthy()
})
