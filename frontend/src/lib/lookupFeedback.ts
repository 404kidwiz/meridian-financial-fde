// Only a server-confirmed slow dependency should trigger progress feedback.
// Keep this cue outside PcmPlayer so it cannot advance the reply clock.
export class LookupFeedback {
  private pending = new Set<string>()
  private timer?: number
  private shown = false
  private closed = false
  private tone?: OscillatorNode

  constructor(
    private display: (dependency?: string) => void,
    private toneContext: () => AudioContext | undefined,
  ) {}

  status(phase: string, dependency?: string) {
    if (this.closed || !dependency) return
    if (phase === 'pending') {
      this.pending.add(dependency)
      if (!this.shown && this.timer === undefined) {
        // The connector has already waited 350 ms. Suppress brief overruns.
        this.timer = window.setTimeout(() => {
          this.timer = undefined
          this.shown = true
          this.display(this.pending.values().next().value)
          const context = this.toneContext()
          if (context?.state === 'running') this.chime(context)
        }, 150)
      }
    } else if (phase === 'complete' || phase === 'deadline') {
      if (!this.pending.delete(dependency)) return
      if (this.pending.size === 0) this.clear(this.shown)
      else if (this.shown) this.display(this.pending.values().next().value)
    }
  }

  // A quiet 90 ms envelope with no speech, network request or audio queue.
  private chime(context: AudioContext) {
    const tone = context.createOscillator()
    const gain = context.createGain()
    const now = context.currentTime
    tone.frequency.value = 520
    gain.gain.setValueAtTime(0, now)
    gain.gain.linearRampToValueAtTime(0.035, now + 0.01)
    gain.gain.linearRampToValueAtTime(0, now + 0.09)
    tone.connect(gain)
    gain.connect(context.destination)
    tone.onended = () => {
      if (this.tone === tone) this.tone = undefined
      tone.disconnect()
      gain.disconnect()
    }
    this.tone = tone
    tone.start(now)
    tone.stop(now + 0.09)
  }

  silence() {
    // Disconnect synchronously before enabling capture or scheduling a real reply.
    this.tone?.disconnect()
    this.tone = undefined
  }

  clear(closed = true) {
    clearTimeout(this.timer)
    this.timer = undefined
    this.silence()
    this.pending.clear()
    this.closed = closed
    if (this.shown) this.display()
    this.shown = false
  }
}
