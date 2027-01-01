import { useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import type { TemplateSummary } from '../api/templates'
import { Icon } from '../components/icons'

type Drag = { from: number; to: number; by: number; height: number }

/** Drag a template by its dots, or use the arrows. */
export function OrderList({ templates, onMove }: { templates: TemplateSummary[]; onMove: (from: number, to: number) => void }) {
  const list = useRef<HTMLUListElement>(null)
  const [drag, setDrag] = useState<Drag>()
  const start = useRef<{ finger: number; from: number; y: number; rows: { top: number; height: number }[] }>(undefined)
  const [said, setSaid] = useState('')

  // A row that moves on the page can lose the focus.
  const pressed = useRef<HTMLButtonElement>(undefined)
  useLayoutEffect(() => {
    pressed.current?.focus()
    pressed.current = undefined
  }, [templates])

  // The list changed during a drag, such as after a failed save. Let go, or the wrong one would move.
  const order = templates.map(({ id }) => id).join()
  useLayoutEffect(() => {
    start.current = undefined
    setDrag(undefined)
  }, [order])

  function move(from: number, to: number) {
    setSaid(`${templates[from]!.name} is now ${to + 1} of ${templates.length}.`)
    onMove(from, to)
  }

  function grab(event: PointerEvent, from: number) {
    if (event.button !== 0 || start.current) return
    event.preventDefault()
    const rows = Array.from(list.current!.children, (row) => {
      const { top, height } = row.getBoundingClientRect()
      return { top: top + window.scrollY, height }
    })
    start.current = { finger: event.pointerId, from, y: event.clientY + window.scrollY, rows }
    list.current!.setPointerCapture(event.pointerId)
    setDrag({ from, to: from, by: 0, height: rows[from]!.height })
  }
  /** How far the row was dragged, and its new place. */
  function place(event: PointerEvent, { from, y, rows }: NonNullable<typeof start.current>) {
    const by = event.clientY + window.scrollY - y
    const middle = ({ top, height }: { top: number; height: number }) => top + height / 2
    const here = middle(rows[from]!) + by
    return { by, to: rows.filter((row, index) => index !== from && middle(row) < here).length }
  }
  // Only the finger that started the drag counts.
  const held = (event: PointerEvent) => start.current?.finger === event.pointerId ? start.current : undefined
  function pull(event: PointerEvent) {
    const grabbed = held(event)
    if (!grabbed) return
    // Near the top or bottom of the screen, a long list comes along.
    if (event.clientY < 80) window.scrollBy(0, -12)
    else if (event.clientY > window.innerHeight - 110) window.scrollBy(0, 12)
    setDrag({ from: grabbed.from, height: grabbed.rows[grabbed.from]!.height, ...place(event, grabbed) })
  }
  function drop(event: PointerEvent) {
    const grabbed = held(event)
    if (!grabbed) return
    start.current = undefined
    setDrag(undefined)
    const { to } = place(event, grabbed)
    if (event.type === 'pointerup' && to !== grabbed.from) move(grabbed.from, to)
  }
  /** While dragging, the other rows make room. Nothing moves in the list itself until the drop. */
  const shift = (index: number) => {
    if (!drag) return undefined
    const { from, to, by, height } = drag
    const room = index === from ? by : index > from && index <= to ? -height : index < from && index >= to ? height : 0
    return { transform: `translateY(${room}px)` }
  }

  return (
    <>
      <ul className="rows ordering" ref={list} onPointerMove={pull} onPointerUp={drop} onPointerCancel={drop}>
        {templates.map(({ id, name }, index) => (
          <li key={id} style={shift(index)} className={drag?.from === index ? 'dragged' : undefined}>
            <span className="grip" aria-hidden="true" onPointerDown={(event) => grab(event, index)}><Icon name="grip" /></span>
            <strong className="words">{name}</strong>
            {([['up', index - 1], ['down', index + 1]] as const).map(([way, to]) => {
              const end = to < 0 || to >= templates.length
              return (
                <button key={way} className="icon-button" aria-label={`Move ${name} ${way}`} aria-disabled={end}
                  onClick={(event) => { if (!end) { pressed.current = event.currentTarget; move(index, to) } }}>
                  <Icon name={way} />
                </button>
              )
            })}
          </li>
        ))}
      </ul>
      <p role="status" className="hidden">{said}</p>
    </>
  )
}
