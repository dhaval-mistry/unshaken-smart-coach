/** Holds the place of a screen until its own issue is built. */
export function Empty({ title, note }: { title: string; note: string }) {
  return (
    <>
      <h1>{title}</h1>
      <p className="muted">{note}</p>
    </>
  )
}
