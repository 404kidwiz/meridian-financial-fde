import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { test, expect, vi } from 'vitest'
import { PcmPlayer } from './pcmPlayer'

test.each([44100, 48000])(
  'downmix and resample %i Hz in 128-sample callbacks with no fractional drift',
  (sampleRate) => {
    const frames: { pcm: ArrayBuffer; epoch: number }[] = []
    const port = {
      onmessage: (_event: { data: number }) => {},
      postMessage: (data: (typeof frames)[number]) => frames.push(data),
    }
    const worklet = readFileSync(new URL('../../public/capture-worklet.js', import.meta.url), 'utf8')
    const registerProcessor = vi.fn()
    runInNewContext(worklet, {
      sampleRate,
      AudioWorkletProcessor: class {
        port = port
      },
      registerProcessor,
    })
    const processor = new registerProcessor.mock.calls[0][1]()
    port.onmessage({ data: 2 })
    for (let i = 0; i < sampleRate; i += 128) {
      const size = Math.min(sampleRate - i, 128)
      processor.process([[new Float32Array(size).fill(0.75), new Float32Array(size).fill(-0.25)]])
    }
    expect(frames).toHaveLength(50)
    for (const frame of frames) {
      expect(frame.epoch).toBe(2)
      expect(frame.pcm.byteLength).toBe(640)
      expect(new DataView(frame.pcm).getInt16(638, true)).toBe(8192)
    }
    port.onmessage({ data: 0 })
    processor.process([[new Float32Array(1024)]])
    expect(frames).toHaveLength(50)
  },
)

test.each([44100, 48000])(
  'playback schedules at 24 kHz on a %i Hz device, preserves odd bytes, isolates old callbacks',
  (sampleRate) => {
    const drained = vi.fn()
    const createBufferSource = vi.fn(() => ({
      start: vi.fn(),
      connect: vi.fn(),
      stop: vi.fn(),
      disconnect: vi.fn(),
      onended: () => {},
    }))
    const createBuffer = vi.fn((_channels: number, n: number, hz: number) => {
      const samples = new Float32Array(n)
      return { duration: n / hz, getChannelData: () => samples }
    })
    const context = {
      currentTime: 1,
      sampleRate,
      createBufferSource,
      createBuffer,
      createAnalyser: () => ({ connect: vi.fn() }),
    }
    const player = new PcmPlayer(context as unknown as AudioContext, drained)
    player.push(new Uint8Array([1, 0, 255]).buffer, 1)
    player.push(new Uint8Array([127, 0, 128]).buffer, 1)
    const sources = createBufferSource.mock.results.map(({ value }) => value)
    expect(createBuffer.mock.calls).toEqual([
      [1, 1, 24000],
      [1, 2, 24000],
    ])
    expect(createBuffer.mock.results[1].value.getChannelData()[0]).toBe(32767 / 32768)
    expect(sources[0].start).toHaveBeenCalledWith(1)
    expect(sources[1].start).toHaveBeenCalledWith(1 + 1 / 24000)
    const stale = sources[0].onended
    player.push(new Uint8Array([88]).buffer, 1)
    expect(player.flush()).toBeCloseTo(3 / 24)
    expect(player.queuedMs).toBe(0)
    for (const source of sources) {
      expect(source.stop).toHaveBeenCalledOnce()
      expect(source.disconnect).toHaveBeenCalledOnce()
    }
    player.push(new Uint8Array([0, 128]).buffer, 2)
    stale()
    expect(drained).not.toHaveBeenCalled()
    expect(createBuffer.mock.results[2].value.getChannelData()[0]).toBe(-1)
    createBufferSource.mock.results[2].value.onended()
    expect(drained).toHaveBeenCalledWith(2)
  },
)
