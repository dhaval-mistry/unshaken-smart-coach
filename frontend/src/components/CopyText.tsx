import { useState } from 'react'
import { Icon } from './icons'

/** Copies plain text. If the browser refuses, the text shows, ready to copy by hand. */
export function CopyText({ text }: { text: string }) {
  const [answer, setAnswer] = useState<'copied' | 'refused'>()
  async function copy() {
    setAnswer(undefined)
    try {
      await navigator.clipboard.writeText(text)
      setAnswer('copied')
    } catch {
      setAnswer('refused')
    }
  }
  return (
    <div className="copy">
      <button className="button" onClick={copy}><Icon name="copy" />Copy text</button>
      <p role="status" className="muted small">
        {answer === 'copied' && 'Copied. Paste it in WhatsApp, a message or an email.'}
        {answer === 'refused' && "The app couldn't copy it. Select the text below and copy it."}
      </p>
      {answer === 'refused' && (
        <textarea readOnly aria-label="Workout as text" rows={8} value={text} onFocus={(event) => event.target.select()} />
      )}
    </div>
  )
}
