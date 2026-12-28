import { useState } from 'react'

/** A small picture before an exercise name. Without one it shows the first letter. */
export function Tile({ name, picture }: { name: string; picture?: string | null }) {
  const [broken, setBroken] = useState<string>()
  return (
    <span className="tile" aria-hidden="true">
      {picture && picture !== broken
        ? <img src={picture} alt="" loading="lazy" onError={() => setBroken(picture)} />
        : Array.from(name)[0]?.toUpperCase()}
    </span>
  )
}
