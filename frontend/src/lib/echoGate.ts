// Hands-free double-talk detector.
//
// Laptop speakers leak the assistant's own voice back into the microphone.
// Browser echo cancellation removes most of it, but the residual can still look
// like speech to the server's 60 ms detector. That counts as a barge-in: Gemini
// stops mid-sentence (audio "goes out"), then answers its own echo (audio
// "comes back"). While the assistant is audible, hold microphone frames until
// they are clearly louder than the echo path predicts from what is playing.
// Real interruptions still pass, with their onset replayed from a short ring.

export const ECHO_TAIL_MS = 300 // Room reverb plus device output and input latency.
const RATIO = 2.5 // Speech must exceed the expected echo by roughly 8 dB.
const FLOOR = 0.01 // About -40 dBFS. Very quiet frames never count as speech.
const LEARN_DOWN = 0.2 // Echo-only frames correct an overestimate quickly.
const LEARN_UP = 0.01 // Speech raises the estimate only slowly.
const MIN_REFERENCE = 0.003 // Ignore near-silent output when learning coupling.
const REFERENCE_FRAMES = 8 // 160 ms of output history covers echo delay.
const VOTE_WINDOW = 8
const OPEN_VOTES = 5 // About 100 ms of speech within 160 ms opens the gate.
const RING_FRAMES = 10 // Replay 200 ms so the first syllable survives.

export class EchoGate {
  private coupling = 1 // Start conservative until the room's echo path is learned.
  private references: number[] = []
  private votes: boolean[] = []
  private ring: ArrayBuffer[] = []
  private open = false
  private lastAudible = Number.NEGATIVE_INFINITY
  heldFrames = 0
  opens = 0

  /** Returns the frames to send now. An empty array holds this frame. */
  process(pcm: ArrayBuffer, mic: number, playing: boolean, output: number, now: number) {
    if (playing) this.lastAudible = now
    if (!playing && now - this.lastAudible >= ECHO_TAIL_MS) {
      this.idle()
      return [pcm]
    }
    this.references.push(playing ? output : 0)
    if (this.references.length > REFERENCE_FRAMES) this.references.shift()
    const reference = Math.max(...this.references)
    const speech = mic >= FLOOR && mic > RATIO * this.coupling * reference
    if (reference > MIN_REFERENCE) {
      const ratio = mic / reference
      const rate = ratio < this.coupling ? LEARN_DOWN : LEARN_UP
      this.coupling = Math.min(2, Math.max(0.001, this.coupling + rate * (ratio - this.coupling)))
    }
    this.votes.push(speech)
    if (this.votes.length > VOTE_WINDOW) this.votes.shift()
    const count = this.votes.filter(Boolean).length
    if (this.open) {
      if (!count) this.open = false
      else return [pcm]
    }
    this.ring.push(pcm)
    if (this.ring.length > RING_FRAMES) this.ring.shift()
    if (count >= OPEN_VOTES) {
      this.open = true
      this.opens++
      const frames = this.ring
      this.ring = []
      return frames
    }
    this.heldFrames++
    return []
  }

  get echoCoupling() {
    return this.coupling
  }

  /** Drop held echo and voting state. The learned room coupling is kept. */
  idle() {
    this.references = []
    this.votes = []
    this.ring = []
    this.open = false
  }
}
