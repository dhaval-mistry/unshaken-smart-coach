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
  progress: 'M4 5v14h16M8 15l3.5-4 3 2.5L20 7',
  history: 'M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17M12 7.5V12l3 2',
  add: 'M12 5v14M5 12h14',
  back: 'M15 5l-7 7 7 7',
  remove: 'M6 6l12 12M18 6L6 18',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  open: 'M6 9l6 6 6-6',
  next: 'M9 5l7 7-7 7',
  copy: 'M9 9h10v11H9zM15 9V4.5H5V15h4',
  up: 'M12 19V5M6 11l6-6 6 6',
  down: 'M12 5v14M6 13l6 6 6-6',
  grip: 'M5 9h14M5 15h14',
  sound: 'M4 9.5v5h3.5l4.5 4v-13l-4.5 4zM15.5 9a4 4 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11',
  quiet: 'M4 9.5v5h3.5l4.5 4v-13l-4.5 4zM16 9.5l5 5M21 9.5l-5 5',
  search: 'M11 4.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13M16 16l4 4',
}

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d={PATHS[name]} />
    </svg>
  )
}
