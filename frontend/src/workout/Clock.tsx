import { useEffect, useRef, useState } from 'react'
import { Icon } from '../components/icons'
import { clock } from '../templates/plan'
import type { RestTime } from './log'
import { beep, restOver, setSound, soundOn, wakeSound } from './sound'

/** Reads the real time every second, so it stays right after the phone sleeps. */
function useNow() {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return now
}

export function Elapsed({ since }: { since: string }) {
  const seconds = Math.max(0, Math.floor((useNow() - Date.parse(since)) / 1000))
  const hours = Math.floor(seconds / 3600)
  return <>{hours ? `${hours}:${clock(seconds % 3600).padStart(5, '0')}` : clock(seconds)}</>
}

/** The seconds left. It ticks right when the number changes, so the beeps fit the clock. */
function useLeft({ from, seconds }: RestTime) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>
    const wait = () => {
      // One look at the time, for the number shown and for the next wait.
      const time = Date.now()
      setNow(time)
      const past = time - from
      if (past < seconds * 1000) timer = setTimeout(wait, 1000 - (past % 1000))
    }
    wait()
    return () => clearTimeout(timer)
  }, [from, seconds])
  return Math.min(seconds, Math.max(0, Math.ceil((from + seconds * 1000 - now) / 1000)))
}

/** "Rest done" shows this long, then the timer goes away by itself. */
const REST_DONE = 5000
/** Beeps at 4, 3, 2 and 1, then says that the rest is over. Shows nothing, so it works on every workout screen. */
export function Bell({ rest, onClose }: { rest: RestTime; onClose: () => void }) {
  const left = useLeft(rest)
  const before = useRef(left)
  useEffect(() => {
    const passed = before.current - left
    before.current = left
    // After the phone slept, many seconds pass at once. It is too late for a sound then.
    if (passed < 1 || passed > 2) return
    if (!left) restOver()
    else if (left <= 4) beep()
  }, [left])
  useEffect(() => {
    // Waits only once the rest is over. A long wait would stand still while the phone sleeps.
    if (left) return undefined
    const timer = setTimeout(onClose, Math.max(0, rest.from + rest.seconds * 1000 + REST_DONE - Date.now()))
    return () => clearTimeout(timer)
  }, [left, rest, onClose])
  return null
}

export function Rest({ rest, next, onSkip }: { rest: RestTime; next: string; onSkip: () => void }) {
  const left = useLeft(rest)
  const [sound, setShown] = useState(soundOn)
  function change() {
    setSound(!sound)
    setShown(!sound)
    // Let them hear what they turned on.
    if (!sound) void wakeSound().then(beep)
  }
  return (
    <div className="resting">
      <span className="clock" role="timer" aria-label="Rest left">{clock(left)}</span>
      <span className="words">
        <strong role="status">{left ? 'Rest' : 'Rest done'}</strong>
        <span className="small">{next}</span>
      </span>
      <button className="sound" aria-label="Sound" aria-pressed={sound} onClick={change}><Icon name={sound ? 'sound' : 'quiet'} /></button>
      <button onClick={onSkip}>{left ? 'Skip' : 'Close'}</button>
    </div>
  )
}
