import { useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import type { TemplateSummary } from '../api/templates'
import { Icon } from '../components/icons'

type Drag = { from: number; to: number; by: number; height: number }

/** Drag a template by its dots, or use the arrows. */
export function OrderList({ templates, onMove }: { templates: TemplateSummary[]; onMove: (from: number, to: number) => void }) {
  const list = useRef<HTMLUListElement>(null)
  const [drag, setDrag] = useState<Drag>()
  const start = useRef<{ y: number; rows: { top: number; height: number }[] }>(undefined)
  const [said, setSaid] = useState('')

  // A row that moves on the page can lose the focus.
  const pressed = useRef<HTMLButtonElement>(undefined)
  useLayoutEffect(() => {
    pressed.current?.focus()
    pressed.current = undefined
  }, [templates])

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
    start.current = { y: event.clientY + window.scrollY, rows }
    list.current!.setPointerCapture(event.pointerId)
    setDrag({ from, to: from, by: 0, height: rows[from]!.height })
  }
  function pull(event: PointerEvent) {
    if (!start.current || !drag) return
    // Near the top or bottom of the screen, a long list comes along.
    if (event.clientY < 80) window.scrollBy(0, -12)
    else if (event.clientY > window.innerHeight - 110) window.scrollBy(0, 12)
    const { y, rows } = start.current
    const by = event.clientY + window.scrollY - y
    const middle = ({ top, height }: { top: number; height: number }) => top + height / 2
    const here = middle(rows[drag.from]!) + by
    const to = rows.filter((row, index) => index !== drag.from && middle(row) < here).length
    setDrag({ ...drag, by, to })
  }
  function drop(event: PointerEvent) {
    if (!start.current) return
    start.current = undefined
    setDrag(undefined)
    if (event.type === 'pointerup' && drag && drag.to !== drag.from) move(drag.from, drag.to)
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
