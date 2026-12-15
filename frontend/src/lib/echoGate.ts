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
const RATIO = 2.0 // Speech must exceed the expected echo by 6 dB (4x power).
const FLOOR = 0.01 // About -40 dBFS. Very quiet frames never count as speech.
const LEARN_RATE = 0.15 // Symmetric coupling adaptation on confirmed echo frames.
const IDLE_COUPLING_FLOOR = 0.3 // Conservative floor across idle/epoch resets when switching headset -> speaker.
const MIN_REFERENCE = 0.003 // Ignore near-silent output when learning coupling.
const MAX_DELAY_FRAMES = 10 // 200 ms of output history covers speaker-to-mic echo delay.
const HISTORY_FRAMES = 16 // 320 ms covers the full 300 ms echo tail.
const STATS_ALPHA = 0.05 // ~400 ms exponential window for lag correlation and RMS ratio.
const LOCK_SCORE = 0.55 // Squared cosine similarity required to lock onto echo delay.
const MIN_ENERGY = 1e-7 // Minimum accumulated reference energy for lag estimation.
const MIN_MIC_ENERGY = 1e-10 // Minimum accumulated mic energy for lag correlation.
const REVERB_DECAY = 0.5 // -6 dB per 20 ms decay after direct delayed echo drops.
const TAIL_LEVEL_ALPHA = 0.15 // Smoothed recent playback level held through the echo tail.
const VOTE_WINDOW = 8
const OPEN_VOTES = 5 // About 100 ms of speech within 160 ms opens the gate.
const RING_FRAMES = 10 // Replay 200 ms so the first syllable survives.

interface HeldFrame {
  pcm: ArrayBuffer
  speech: boolean
  echo: boolean
}

export class EchoGate {
  private coupling = 1 // Start conservative until the room's echo path is learned.
  private history: number[] = []
  private xx = new Float64Array(MAX_DELAY_FRAMES + 1)
  private xy = new Float64Array(MAX_DELAY_FRAMES + 1)
  private yy = 0
  private activeFrames = 0
  private delay = 0
  private delayLocked = false
  private reverbFloor = 0
  private tailLevel = 0
  private votes: boolean[] = []
  private ring: HeldFrame[] = []
  private open = false
  private lastAudible = Number.NEGATIVE_INFINITY
  heldFrames = 0
  opens = 0

  private lag(k: number) {
    const index = this.history.length - 1 - k
    return index >= 0 ? this.history[index] : 0
  }

  private maxLag(from: number, to: number) {
    let peak = 0
    for (let k = from; k <= to; k++) {
      const value = this.lag(k)
      if (value > peak) peak = value
    }
    return peak
  }

  private updateModel(mic: number, broadRef: number) {
    if (broadRef <= MIN_REFERENCE && mic < FLOOR) return
    this.activeFrames++
    const decay = 1 - STATS_ALPHA
    this.yy = decay * this.yy + STATS_ALPHA * mic * mic
    for (let k = 0; k <= MAX_DELAY_FRAMES; k++) {
      const ref = this.lag(k)
      this.xx[k] = decay * this.xx[k] + STATS_ALPHA * ref * ref
      this.xy[k] = decay * this.xy[k] + STATS_ALPHA * ref * mic
    }

    // Wait until every candidate lag has had a chance to receive delayed echo
    // before locking delay or lowering the conservative startup coupling.
    if (this.activeFrames <= MAX_DELAY_FRAMES) return

    let bestLag = -1
    let bestScore = -1
    if (this.yy > MIN_MIC_ENERGY) {
      for (let k = 0; k <= MAX_DELAY_FRAMES; k++) {
        const energy = this.xx[k]
        if (energy <= MIN_ENERGY) continue
        const score = (this.xy[k] * this.xy[k]) / (energy * this.yy)
        if (score > bestScore + 1e-4) {
          bestScore = score
          bestLag = k
        }
      }
    }

    if (bestLag >= 0 && bestScore >= LOCK_SCORE) {
      this.delay = bestLag
      this.delayLocked = true
      const estimated = Math.sqrt(this.yy / this.xx[bestLag])
      this.coupling = Math.min(
        2,
        Math.max(0.001, this.coupling + LEARN_RATE * (estimated - this.coupling)),
      )
      return
    }

    this.delayLocked = false
    if (this.yy <= MIN_MIC_ENERGY && this.xx[MAX_DELAY_FRAMES] > MIN_ENERGY) {
      this.coupling = Math.min(
        2,
        Math.max(0.001, this.coupling + LEARN_RATE * (0.001 - this.coupling)),
      )
    } else if (bestLag >= 0) {
      const estimated = Math.sqrt(this.yy / this.xx[bestLag])
      const target = Math.max(this.coupling * 0.5, estimated)
      this.coupling = Math.min(
        2,
        Math.max(0.001, this.coupling + LEARN_RATE * (target - this.coupling)),
      )
    }
  }

  private preserveTailOnset(mic: number): ArrayBuffer[] {
    if (!this.ring.length || this.open) return []
    // Preserve trailing candidate speech onset plus any clean quiet pre-roll
    // within the 200 ms pre-roll window without replaying echo frames.
    const maxHeld = RING_FRAMES - 1
    const collected: HeldFrame[] = []
    for (let i = this.ring.length - 1; i >= 0 && collected.length < maxHeld; i--) {
      const entry = this.ring[i]
      if (entry.echo) break
      collected.push(entry)
    }
    if (!collected.length) return []
    collected.reverse()
    const speechCount = collected.filter((entry) => entry.speech).length
    if (!speechCount) return []
    if (speechCount === 1 && mic < FLOOR) return []
    return collected.map((entry) => entry.pcm)
  }

  /** Returns the frames to send now. An empty array holds this frame. */
  process(pcm: ArrayBuffer, mic: number, playing: boolean, output: number, now: number) {
    if (playing) this.lastAudible = now
    if (!playing && now - this.lastAudible >= ECHO_TAIL_MS) {
      const onset = this.preserveTailOnset(mic)
      this.idle()
      return [...onset, pcm]
    }
    const currentOutput = playing ? output : 0
    this.history.push(currentOutput)
    if (this.history.length > HISTORY_FRAMES) this.history.shift()

    if (playing && currentOutput > MIN_REFERENCE) {
      this.tailLevel =
        this.tailLevel > 0
          ? this.tailLevel + TAIL_LEVEL_ALPHA * (currentOutput - this.tailLevel)
          : currentOutput
    }

    const broadRef = this.maxLag(0, MAX_DELAY_FRAMES)
    let reference: number
    if (this.delayLocked) {
      // Bracket the estimated delay by +-1 frame to cover the 48 kHz 512-sample
      // meter shift (~10.67 ms vs 20 ms mic frames) and minor delay jitter.
      const direct = this.maxLag(
        Math.max(0, this.delay - 1),
        Math.min(this.delay + 1, HISTORY_FRAMES - 1),
      )
      this.reverbFloor = Math.max(direct, this.reverbFloor * REVERB_DECAY)
      reference = Math.max(direct, this.reverbFloor)
    } else {
      reference = broadRef
      this.reverbFloor = Math.max(broadRef, this.reverbFloor * REVERB_DECAY)
    }
    if (!playing) {
      reference = Math.max(reference, this.tailLevel)
    }

    const speech = mic >= FLOOR && mic > RATIO * this.coupling * reference
    if (playing && !this.open && !speech) {
      this.updateModel(mic, broadRef)
    }
    this.votes.push(speech)
    if (this.votes.length > VOTE_WINDOW) this.votes.shift()
    const count = this.votes.filter(Boolean).length
    if (this.open) {
      if (!count) this.open = false
      else return [pcm]
    }
    const echo = !speech && (playing || mic >= FLOOR)
    this.ring.push({ pcm, speech, echo })
    if (this.ring.length > RING_FRAMES) this.ring.shift()
    if (count >= OPEN_VOTES) {
      this.open = true
      this.opens++
      const frames = this.ring.map((entry) => entry.pcm)
      this.ring = []
      return frames
    }
    this.heldFrames++
    return []
  }

  get echoCoupling() {
    return this.coupling
  }

  /** Drop held echo, refs, voting state, and active tail, restoring a conservative coupling floor. */
  idle() {
    this.coupling = Math.max(this.coupling, IDLE_COUPLING_FLOOR)
    this.history = []
    this.xx.fill(0)
    this.xy.fill(0)
    this.yy = 0
    this.activeFrames = 0
    this.delay = 0
    this.delayLocked = false
    this.reverbFloor = 0
    this.tailLevel = 0
    this.votes = []
    this.ring = []
    this.open = false
    this.lastAudible = Number.NEGATIVE_INFINITY
  }
}
