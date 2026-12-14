// One instance per call. The device resamples 24 kHz mono at normal speed.
export class PcmPlayer {
  private readonly sources = new Set<AudioBufferSourceNode>()
  private readonly meter: AnalyserNode
  private readonly samples = new Float32Array(512)
  private cursor = 0
  private carry?: number
  private generation = -1

  constructor(
    private context: AudioContext,
    private drained: (generation: number) => void,
  ) {
    this.meter = context.createAnalyser()
    this.meter.fftSize = this.samples.length
    this.meter.connect(context.destination)
  }

  get queuedMs() {
    return Math.max(0, this.cursor - this.context.currentTime) * 1000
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
    source.connect(this.meter)
    source.onended = () => {
      if (generation !== this.generation || !this.sources.delete(source)) return
      source.disconnect()
      if (!this.playing && generation === this.generation) this.drained(generation)
    }
    this.sources.add(source)
    const start = Math.max(this.context.currentTime, this.cursor)
    source.start(start)
    this.cursor = start + buffer.duration
    return start
  }

  flush() {
    const queued = this.queuedMs
    for (const source of this.sources) {
      source.onended = null
      source.stop()
      source.disconnect()
    }
    this.sources.clear()
    this.carry = undefined
    this.cursor = 0
    return queued
  }

  close() {
    this.flush()
    this.meter.disconnect()
  }
}
