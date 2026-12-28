import { useState } from 'react'
import { keepLook, shownLook, type Look } from '../look'

const LOOKS: [Look, string][] = [['device', 'Same as my device'], ['light', 'Light'], ['dark', 'Dark']]

/** Changes at once. There is nothing to save, because only this device uses it. */
export function LookChoice() {
  const [look, setLook] = useState(shownLook)
  return (
    <fieldset>
      <legend>Look on this device</legend>
      {LOOKS.map(([value, words]) => (
        <label key={value}>
          <input type="radio" name="look" checked={look === value} onChange={() => { keepLook(value); setLook(value) }} />{words}
        </label>
      ))}
    </fieldset>
  )
}
