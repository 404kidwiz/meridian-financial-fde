// One instance per call. The device resamples 24 kHz mono at normal speed.
const FADE_SEC = 0.008
const CLEANUP_MS = 20

export class PcmPlayer {
  private readonly sources = new Set<AudioBufferSourceNode>()
  private readonly meter: AnalyserNode
  private readonly samples = new Float32Array(512)
  private readonly cleanups = new Set<() => void>()
  private gain: GainNode
  private cursor = 0
  private maxGap = 0
  private carry?: number
  private generation = -1

  constructor(
    private context: AudioContext,
    private drained: (generation: number) => void,
    private onStateChange?: (state: AudioContextState) => void,
  ) {
    this.meter = context.createAnalyser()
    this.meter.fftSize = this.samples.length
    this.meter.connect(context.destination)
    this.gain = this.createBranch()
    this.context.addEventListener?.('statechange', this.handleStateChange)
  }

  private createBranch() {
    const gain = this.context.createGain()
    gain.gain.setValueAtTime(1, this.context.currentTime)
    gain.connect(this.meter)
    return gain
  }

  private handleStateChange = () => {
    if (
      this.context.state === 'running' &&
      this.playing &&
      this.cursor < this.context.currentTime
    ) {
      this.cursor = this.context.currentTime
    }
    this.onStateChange?.(this.context.state)
  }

  get suspended() {
    const state = this.context.state as string | undefined
    return state === 'suspended' || state === 'interrupted'
  }

  get queuedMs() {
    return Math.max(0, this.cursor - this.context.currentTime) * 1000
  }
  get maxGapMs() {
    return this.maxGap * 1000
  }
  get playing() {
    return this.sources.size > 0
  }

  level() {
    this.meter.getFloatTimeDomainData(this.samples)
    return Math.sqrt(
      this.samples.reduce((sum, sample) => sum + sample * sample, 0) / this.samples.length,
    )
  }

  push(pcm: ArrayBuffer, generation: number) {
    if (generation < this.generation || !pcm.byteLength) return
    if (generation !== this.generation) this.flush()
    this.generation = generation
    if (this.context.state === 'suspended') void this.context.resume()
    let bytes = new Uint8Array(pcm)
    if (this.carry !== undefined) {
      const combined = new Uint8Array(bytes.length + 1)
      combined[0] = this.carry
      combined.set(bytes, 1)
      bytes = combined
    }
    this.carry = bytes.length % 2 ? bytes[bytes.length - 1] : undefined
    const count = Math.floor(bytes.length / 2)
    if (!count) return
    const view = new DataView(bytes.buffer)
    const buffer = this.context.createBuffer(1, count, 24000)
    const samples = buffer.getChannelData(0)
    for (let i = 0; i < count; i++) samples[i] = view.getInt16(2 * i, true) / 32768
    const source = this.context.createBufferSource()
    source.buffer = buffer
    source.connect(this.gain)
    source.onended = () => {
      if (generation !== this.generation || !this.sources.delete(source)) return
      source.disconnect()
      if (!this.playing && generation === this.generation) this.drained(generation)
    }
    this.sources.add(source)
    const start = Math.max(this.context.currentTime, this.cursor)
    if (this.cursor) this.maxGap = Math.max(this.maxGap, start - this.cursor)
    source.start(start)
    this.cursor = start + buffer.duration
    return start
  }

  flush(immediate = false) {
    const queued = this.queuedMs
    const oldSources = [...this.sources]
    const oldGain = this.gain
    this.sources.clear()
    this.carry = undefined
    this.cursor = 0
    this.maxGap = 0

    if (!oldSources.length) return queued

    this.gain = this.createBranch()
    const now = this.context.currentTime
    const canFade = !immediate && this.context.state !== 'closed'
    if (canFade) {
      oldGain.gain.cancelScheduledValues?.(now)
      oldGain.gain.setValueAtTime(oldGain.gain.value ?? 1, now)
      oldGain.gain.linearRampToValueAtTime(0, now + FADE_SEC)
      for (const source of oldSources) {
        source.onended = () => {
          if (!this.sources.has(source)) source.disconnect()
        }
        try {
          source.stop(now + FADE_SEC)
        } catch {
          if (!this.sources.has(source)) source.disconnect()
        }
      }
      let done = false
      const finalize = () => {
        if (done) return
        done = true
        this.cleanups.delete(cleanup)
        for (const source of oldSources) {
          source.onended = null
          if (!this.sources.has(source)) source.disconnect()
        }
        oldGain.disconnect()
      }
      const timer = globalThis.setTimeout(finalize, CLEANUP_MS)
      const cleanup = () => {
        globalThis.clearTimeout(timer)
        finalize()
      }
      this.cleanups.add(cleanup)
    } else {
      for (const source of oldSources) {
        source.onended = null
        try {
          source.stop()
        } catch {
          // Source may already be stopped.
        }
        source.disconnect()
      }
      oldGain.disconnect()
    }
    return queued
  }

  close() {
    this.context.removeEventListener?.('statechange', this.handleStateChange)
    for (const cleanup of [...this.cleanups]) cleanup()
    this.flush(true)
    this.gain.disconnect()
    this.meter.disconnect()
  }
}
