/** Stands before an exercise name. Pictures come with issue #87. */
export const Tile = ({ name }: { name: string }) => (
  <span className="tile" aria-hidden="true">{Array.from(name)[0]?.toUpperCase()}</span>
)
