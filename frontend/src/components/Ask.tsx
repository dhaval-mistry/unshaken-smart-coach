import { useEffect, useRef } from 'react'

/** Asks before something important. Escape means "keep". */
export function Ask({ title, note, yes, no, safe, busy, problem, onYes, onNo }: {
  title: string
  note?: string
  yes: string
  no: string
  /** Nothing is lost by saying yes. */
  safe?: boolean
  busy?: boolean
  problem?: string
  onYes: () => void
  onNo: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { dialog.current?.showModal() }, [])
  return (
    <dialog ref={dialog} aria-labelledby="ask-title" onCancel={(event) => { event.preventDefault(); if (!busy) onNo() }}>
      <div className="stack">
        <h2 id="ask-title">{title}</h2>
        {note && <p className="muted">{note}</p>}
        {problem && <p role="alert">{problem}</p>}
        <button className="button" onClick={onNo} disabled={busy}>{no}</button>
        <button className={`button ${safe ? 'primary' : 'danger'}`} onClick={onYes} disabled={busy}>{yes}</button>
      </div>
    </dialog>
  )
}
