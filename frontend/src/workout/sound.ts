/** The sounds of the rest timer. They are made here, so there are no sound files to load. */
const SOUND = 'unshaken-sound'
let context: AudioContext | undefined
// Private windows can refuse to remember. Then it lasts until the app closes.
let off = false

export function soundOn() {
  try {
    return (localStorage.getItem(SOUND) ?? (off ? 'off' : 'on')) === 'on'
  } catch {
    return !off
  }
}
export function setSound(on: boolean) {
  off = !on
  try {
    localStorage.setItem(SOUND, on ? 'on' : 'off')
  } catch {
    // See above.
  }
}

/** Phones allow sound only after a tap, so call this from one. */
export async function wakeSound() {
  if (!soundOn()) return
  try {
    context ??= new AudioContext()
    if (context.state !== 'running') await context.resume()
  } catch {
    // No sound here. The timer still shows.
  }
}

/** Gives the speaker back when the workout is closed. */
export function closeSound() {
  void context?.close().catch(() => undefined)
  context = undefined
}

function play(pitch: number, seconds: number) {
  // A sleeping one would play everything later, all at once.
  if (!soundOn() || context?.state !== 'running') return
  const start = context.currentTime
  const tone = context.createOscillator()
  const volume = context.createGain()
  tone.frequency.value = pitch
  // Starting and ending softly avoids a click.
  volume.gain.setValueAtTime(0.0001, start)
  volume.gain.exponentialRampToValueAtTime(0.3, start + 0.01)
  volume.gain.exponentialRampToValueAtTime(0.0001, start + seconds)
  tone.connect(volume).connect(context.destination)
  tone.start(start)
  tone.stop(start + seconds)
}
export const beep = () => play(880, 0.12)
/** Vibrates with the sound off too. An iPhone can't from a website. */
export function restOver() {
  play(1320, 0.6)
  navigator.vibrate?.([200, 100, 200])
}
