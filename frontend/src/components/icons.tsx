export function Logo({ width = 42 }: { width?: number }) {
  return (
    <svg role="img" aria-label="UNShaken" width={width} viewBox="0 0 54 36" fill="none" stroke="currentColor" strokeLinecap="round" className="logo">
      <path d="M18 5v13a9 9 0 0 0 18 0V5" strokeWidth="7" />
      <path d="M9 9v14M45 9v14" strokeWidth="4" />
      <path d="M3 13v6M51 13v6" strokeWidth="3" />
    </svg>
  )
}

const PATHS = {
  workouts: 'M8 12h8M8 7v10M16 7v10M4.5 9.5v5M19.5 9.5v5',
  exercises: 'M9 7h11M9 12h11M9 17h11M4.5 7h.01M4.5 12h.01M4.5 17h.01',
  history: 'M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17M12 7.5V12l3 2',
}

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d={PATHS[name]} />
    </svg>
  )
}
