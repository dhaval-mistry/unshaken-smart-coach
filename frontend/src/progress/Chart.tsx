import { dayWords, shown, withUnit, type Kind, type Point, type Units } from './numbers'

const LEFT = 44, RIGHT = 350, TOP = 14, BOTTOM = 170

/** One line over time. The list under it holds the same numbers in words. */
export function Chart({ name, points, kind, units, target }: {
  name: string
  points: Point[]
  kind: Kind
  units: Units
  target?: number | null
}) {
  const first = points[0]!, last = points[points.length - 1]!
  const values = points.map((point) => point.value).concat(target ?? [])
  const space = (Math.max(...values) - Math.min(...values)) * 0.12 || 1
  const low = Math.min(...values) - space, high = Math.max(...values) + space
  const start = Date.parse(first.day), length = Date.parse(last.day) - start

  const x = (day: string) => (length ? LEFT + 6 + ((Date.parse(day) - start) / length) * (RIGHT - LEFT - 12) : (LEFT + RIGHT) / 2)
  const y = (value: number) => TOP + ((high - value) / (high - low)) * (BOTTOM - TOP)
  const say = (value: number) => withUnit(value, kind, units)
  const words = [
    `${name}: ${say(first.value)} on ${dayWords(first.day)}`,
    length > 0 && `${say(last.value)} on ${dayWords(last.day)}`,
    target != null && `target ${say(target)}`,
  ].filter(Boolean).join(', ')

  return (
    <svg role="img" aria-label={words} viewBox="0 0 356 196" className="chart">
      {[0.1, 0.5, 0.9].map((part) => {
        const value = low + (high - low) * part
        return (
          <g key={part}>
            <line x1={LEFT} x2={RIGHT} y1={y(value)} y2={y(value)} className="grid" />
            <text x={LEFT - 6} y={y(value) + 4} textAnchor="end">{shown(value, kind, units).toFixed(1)}</text>
          </g>
        )
      })}
      {target != null && (
        <>
          <line x1={LEFT} x2={RIGHT} y1={y(target)} y2={y(target)} className="target" />
          <text x={LEFT + 4} y={y(target) - 6}>Target {say(target)}</text>
        </>
      )}
      <polyline points={points.map((point) => `${x(point.day)},${y(point.value)}`).join(' ')} />
      {/* Many dots would hide the line. */}
      {(points.length <= 20 ? points : [last]).map((point) => (
        <circle key={point.day} cx={x(point.day)} cy={y(point.value)} r="4.5">
          <title>{`${dayWords(point.day)}: ${say(point.value)}`}</title>
        </circle>
      ))}
      <text x={length ? LEFT : (LEFT + RIGHT) / 2} y="190" textAnchor={length ? 'start' : 'middle'}>{dayWords(first.day)}</text>
      {length > 0 && <text x={RIGHT} y="190" textAnchor="end">{dayWords(last.day)}</text>}
    </svg>
  )
}
