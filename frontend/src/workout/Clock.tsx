import { useEffect, useState } from 'react'
import { clock } from '../templates/plan'
import type { RestTime } from './log'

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

export function Rest({ rest, next, onSkip }: { rest: RestTime; next: string; onSkip: () => void }) {
  const left = Math.min(rest.seconds, Math.max(0, Math.ceil((rest.from + rest.seconds * 1000 - useNow()) / 1000)))
  return (
    <div className="resting">
      <span className="clock" role="timer" aria-label="Rest left">{clock(left)}</span>
      <span className="words">
        <strong role="status">{left ? 'Rest' : 'Rest done'}</strong>
        <span className="small">{next}</span>
      </span>
      <button onClick={onSkip}>{left ? 'Skip' : 'Close'}</button>
    </div>
  )
}
