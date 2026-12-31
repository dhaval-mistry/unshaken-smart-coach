import { useState } from 'react'
import { Link } from 'react-router'
import { readProgress, type Entry, type MyBody } from '../api/progress'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { Chart } from '../progress/Chart'
import { dayBefore, dayWords, NUMBERS, pointsOf, RANGES, shown, withUnit } from '../progress/numbers'
import { useLoad } from '../session'

export function Progress() {
  const { data, problem, reload } = useLoad(readProgress)
  return (
    <div className="stack library trend">
      <h1>Progress</h1>
      {!data && <Status problem={problem} reload={reload} />}
      {data && (
        <>
          <Link to="/progress/add" className="button primary">Add numbers</Link>
          {data.entries.length > 0 ? <Trend entries={data.entries} myBody={data.my_body} />
            : <p className="note">Add your weight or a measurement to start. Your chart grows with each day you add.</p>}
          <Link to="/progress/my-body" className="button">My body</Link>
        </>
      )}
    </div>
  )
}

function Trend({ entries, myBody }: { entries: Entry[]; myBody: MyBody }) {
  const [at, setAt] = useState(() => Math.max(0, NUMBERS.findIndex(({ key }) => pointsOf(entries, key).length > 0)))
  const [days, setDays] = useState(30)
  const { key, name, kind } = NUMBERS[at]!
  const all = pointsOf(entries, key)
  const since = dayBefore(days)
  const points = all.filter((point) => point.day >= since)
  const first = points[0], last = points[points.length - 1], newest = all[all.length - 1]
  const target = kind === 'weight' ? myBody.target_weight_kg : null

  return (
    <>
      <div className="tabs" role="group" aria-label="Number to show">
        {NUMBERS.map((number, index) => (
          <button key={number.key} aria-pressed={index === at} onClick={(event) => {
            setAt(index)
            event.currentTarget.scrollIntoView?.({ block: 'nearest', inline: 'center' })
          }}>{number.name}</button>
        ))}
      </div>
      <div className="ranges" role="group" aria-label="Time to show">
        {RANGES.map((range) => (
          <button key={range.days} className="pill" aria-pressed={range.days === days} onClick={() => setDays(range.days)}>{range.name}</button>
        ))}
      </div>
      {first && last ? (
        <>
          <p>
            <strong className="now">{withUnit(last.value, kind, myBody)}</strong><br />
            <span className="muted">{[change(first, last), toTarget(last.value)].filter(Boolean).join(' · ')}</span>
          </p>
          <Chart name={name} points={points} kind={kind} units={myBody} target={target} />
          <ul className="rows">
            {points.toReversed().map((point) => (
              <li key={point.day}>
                <Link to={`/progress/${point.day}`} className="row">
                  <span className="words">{dayWords(point.day)}</span>
                  {withUnit(point.value, kind, myBody)}
                  <Icon name="next" />
                </Link>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="note">
          {newest
            ? <>Nothing in this time. Your last one is <Link to={`/progress/${newest.day}`}>{withUnit(newest.value, kind, myBody)} on {dayWords(newest.day)}</Link>.</>
            : `No ${name.toLowerCase()} numbers yet.`}
        </p>
      )}
    </>
  )

  /** Uses the numbers as they are shown, so the sum always looks right. */
  function gap(a: number, b: number) {
    return Number((shown(a, kind, myBody) - shown(b, kind, myBody)).toFixed(2))
  }
  function inWords(size: number) {
    return `${Math.abs(size)}${kind === 'percent' ? '%' : ` ${kind === 'weight' ? myBody.preferred_weight_unit : myBody.length_unit}`}`
  }
  function change(from: { day: string; value: number }, to: { day: string; value: number }) {
    if (from.day === to.day) return dayWords(to.day)
    const size = gap(to.value, from.value)
    return `${size === 0 ? 'No change' : `${inWords(size)} ${size < 0 ? 'less' : 'more'}`} since ${dayWords(from.day)}`
  }
  function toTarget(now: number) {
    if (target == null) return ''
    const size = gap(now, target)
    return size === 0 ? 'At your target' : `${inWords(size)} to target`
  }
}
