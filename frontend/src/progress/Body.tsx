import type { ReactNode } from 'react'
import type { NumberKey } from '../api/progress'

const TORSO = 'M46 52Q70 46 94 52Q104 54 102 68L94 100Q91 118 95 130Q100 146 99 164L41 164Q40 146 45 130Q49 118 46 100L38 68Q36 54 46 52Z'

/** The same limb on both sides. */
function Pair({ from: [x1, y1], to: [x2, y2], wide }: { from: [number, number]; to: [number, number]; wide: number }) {
  return (
    <g stroke="currentColor" strokeWidth={wide} strokeLinecap="round">
      <line x1={x1} y1={y1} x2={x2} y2={y2} />
      <line x1={140 - x1} y1={y1} x2={140 - x2} y2={y2} />
    </g>
  )
}
const Band = ({ top, tall }: { top: number; tall: number }) => (
  <rect x="30" y={top} width="80" height={tall} fill="currentColor" clipPath="url(#torso)" />
)

const PARTS: Partial<Record<NumberKey, ReactNode>> = {
  neck_cm: <rect x="61" y="36" width="18" height="17" fill="currentColor" />,
  chest_cm: <Band top={66} tall={22} />,
  bicep_cm: <Pair from={[39, 66]} to={[29, 100]} wide={14} />,
  forearm_cm: <Pair from={[27, 110]} to={[20, 142]} wide={11} />,
  waist_cm: <Band top={108} tall={16} />,
  hips_cm: <Band top={140} tall={18} />,
  thigh_cm: <Pair from={[55, 172]} to={[54, 206]} wide={23} />,
  calf_cm: <Pair from={[54, 222]} to={[54, 256]} wide={16} />,
}

/** Lights up the chosen part. Only a help for the eye: every part has its own typing box. */
export function Body({ chosen, onChoose }: { chosen?: NumberKey; onChoose: (part: NumberKey) => void }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 140 290" className="body">
      <clipPath id="torso"><path d={TORSO} /></clipPath>
      <circle cx="70" cy="22" r="17" fill="currentColor" />
      <path d={TORSO} fill="currentColor" />
      <Pair from={[39, 62]} to={[28, 106]} wide={14} />
      <Pair from={[28, 106]} to={[19, 148]} wide={11} />
      <Pair from={[55, 166]} to={[54, 212]} wide={23} />
      <Pair from={[54, 212]} to={[54, 268]} wide={16} />
      <Pair from={[52, 274]} to={[46, 276]} wide={11} />
      {Object.entries(PARTS).map(([key, shape]) => (
        <g key={key} data-part={key} className={key === chosen ? 'part chosen' : 'part'} onClick={() => onChoose(key as NumberKey)}>{shape}</g>
      ))}
    </svg>
  )
}
