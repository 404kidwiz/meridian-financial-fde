// Average each input time interval into 16 kHz output bins. A fractional
// boundary carries across callbacks, including at 44.1 kHz and on stereo input.
class CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.port.onmessage = ({ data }) => {
      if (data === 0 && this.epoch && this.index > 0) {
        for (let j = this.index; j < 320; j++) this.frame.setInt16(2 * j, 0, true)
        const pcm = this.frame.buffer
        this.port.postMessage({ epoch: this.epoch, pcm, rms: Math.sqrt(this.power / 320) }, [pcm])
      }
      this.epoch = data
      this.remaining = sampleRate
      this.sum = this.index = this.power = 0
      this.frame = new DataView(new ArrayBuffer(640))
    }
  }

  process(inputs) {
    const channels = inputs[0]
    if (!this.epoch || !channels.length) return true
    for (let i = 0; i < channels[0].length; i++) {
      let mono = 0
      for (const channel of channels) mono += channel[i]
      mono /= channels.length
      let weight = 16000
      while (weight) {
        const part = Math.min(weight, this.remaining)
        this.sum += mono * part
        weight -= part
        this.remaining -= part
        if (this.remaining) continue
        const value = Math.min(1, Math.max(-1, this.sum / sampleRate))
        this.power += value * value
        this.frame.setInt16(2 * this.index++, Math.round(value * (value < 0 ? 32768 : 32767)), true)
        this.remaining = sampleRate
        this.sum = 0
        if (this.index === 320) {
          const pcm = this.frame.buffer
          this.port.postMessage({ epoch: this.epoch, pcm, rms: Math.sqrt(this.power / 320) }, [pcm])
          this.frame = new DataView(new ArrayBuffer(640))
          this.index = this.power = 0
        }
      }
    }
    return true
  }
}
registerProcessor('capture-pcm16', CaptureProcessor)
