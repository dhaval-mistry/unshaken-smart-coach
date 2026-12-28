import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { readLook, showLook } from './look'
import { open, SIGNED_IN } from './test/open'

afterEach(() => showLook('device'))

test('I choose dark in my profile and this device remembers it', async () => {
  const fetch = open('/profile', SIGNED_IN)
  expect((await screen.findByRole<HTMLInputElement>('radio', { name: 'Same as my device' })).checked).toBe(true)
  const calls = fetch.mock.calls.length
  await userEvent.click(screen.getByRole('radio', { name: 'Dark' }))
  expect(document.documentElement.dataset.look).toBe('dark')
  expect(readLook()).toBe('dark')
  expect(fetch.mock.calls.length).toBe(calls)
  await userEvent.click(screen.getByRole('radio', { name: 'Same as my device' }))
  expect(document.documentElement.dataset.look).toBe('device')
})

test('the choice works when the browser refuses to remember it', async () => {
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('refused') })
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('refused') })
  open('/profile', SIGNED_IN)
  await userEvent.click(await screen.findByRole('radio', { name: 'Light' }))
  expect(document.documentElement.dataset.look).toBe('light')
  expect(screen.getByRole<HTMLInputElement>('radio', { name: 'Light' }).checked).toBe(true)
})

test('the bar above the page follows the choice', () => {
  document.head.innerHTML = '<meta name="theme-color" media="(prefers-color-scheme: light)"><meta name="theme-color" media="(prefers-color-scheme: dark)">'
  const colors = () => [...document.querySelectorAll('meta')].map((one) => one.content)
  showLook('dark')
  expect(colors()).toEqual(['#0d1424', '#0d1424'])
  showLook('device')
  expect(colors()).toEqual(['#f4f7fe', '#0d1424'])
  document.head.innerHTML = ''
})
