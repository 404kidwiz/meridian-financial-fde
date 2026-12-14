import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { test, expect, vi, afterEach } from 'vitest'
import { PcmPlayer } from './pcmPlayer'

afterEach(() => {
  vi.useRealTimers()
})

function loadWorklet(sampleRate: number) {
  const frames: { pcm: ArrayBuffer; epoch: number; rms: number }[] = []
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
  return { frames, port, processor }
}

function makeGain() {
  return {
    gain: {
      value: 1,
      cancelScheduledValues: vi.fn(),
      setValueAtTime: vi.fn(),
      linearRampToValueAtTime: vi.fn(),
    },
    connect: vi.fn(),
    disconnect: vi.fn(),
  }
}

test.each([44100, 48000])(
  'downmix and resample %i Hz in 128-sample callbacks with no fractional drift',
  (sampleRate) => {
    const { frames, port, processor } = loadWorklet(sampleRate)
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

test('capture worklet zero-pads and flushes a trailing partial frame when capture stops', () => {
  const { frames, port, processor } = loadWorklet(48000)
  port.onmessage({ data: 5 })
  // 480 samples at 48 kHz -> 160 output samples at 16 kHz (half of a 320-sample frame)
  processor.process([[new Float32Array(480).fill(0.5)]])
  expect(frames).toHaveLength(0)
  port.onmessage({ data: 0 })
  expect(frames).toHaveLength(1)
  expect(frames[0].epoch).toBe(5)
  expect(frames[0].pcm.byteLength).toBe(640)
  const view = new DataView(frames[0].pcm)
  expect(view.getInt16(0, true)).toBe(16384)
  expect(view.getInt16(318, true)).toBe(16384)
  expect(view.getInt16(320, true)).toBe(0)
  expect(view.getInt16(638, true)).toBe(0)
})

test.each([44100, 48000])(
  'playback schedules at 24 kHz on a %i Hz device, preserves odd bytes, isolates old callbacks',
  (sampleRate) => {
    vi.useFakeTimers()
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
    const gains: ReturnType<typeof makeGain>[] = []
    const createGain = vi.fn(() => {
      const g = makeGain()
      gains.push(g)
      return g
    })
    const context = {
      currentTime: 1,
      sampleRate,
      state: 'running',
      createBufferSource,
      createBuffer,
      createGain,
      createAnalyser: () => ({ connect: vi.fn(), disconnect: vi.fn() }),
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
    expect(sources[0].connect).toHaveBeenCalledWith(gains[0])
    expect(sources[0].start).toHaveBeenCalledWith(1)
    expect(sources[1].start).toHaveBeenCalledWith(1 + 1 / 24000)
    const stale = sources[0].onended
    player.push(new Uint8Array([88]).buffer, 1)
    expect(player.flush()).toBeCloseTo(3 / 24)
    expect(player.queuedMs).toBe(0)
    expect(player.playing).toBe(false)
    expect(gains).toHaveLength(2)
    expect(gains[0].gain.linearRampToValueAtTime).toHaveBeenCalledWith(0, 1.008)
    for (const source of sources) {
      expect(source.stop).toHaveBeenCalledWith(1.008)
      expect(source.disconnect).not.toHaveBeenCalled()
    }
    player.push(new Uint8Array([0, 128]).buffer, 2)
    expect(createBufferSource.mock.results[2].value.connect).toHaveBeenCalledWith(gains[1])
    vi.advanceTimersByTime(25)
    for (const source of sources) {
      expect(source.disconnect).toHaveBeenCalledOnce()
    }
    expect(gains[0].disconnect).toHaveBeenCalledOnce()
    expect(gains[1].disconnect).not.toHaveBeenCalled()
    stale()
    expect(drained).not.toHaveBeenCalled()
    expect(createBuffer.mock.results[2].value.getChannelData()[0]).toBe(-1)
    createBufferSource.mock.results[2].value.onended()
    expect(drained).toHaveBeenCalledWith(2)
    player.close()
  },
)

test('push resumes a suspended AudioContext and statechange notifies listener', () => {
  const listeners = new Map<string, Set<() => void>>()
  const resume = vi.fn().mockResolvedValue(undefined)
  const onStateChange = vi.fn()
  const context = {
    currentTime: 2,
    sampleRate: 48000,
    state: 'suspended' as AudioContextState,
    resume,
    addEventListener: (type: string, fn: () => void) => {
      if (!listeners.has(type)) listeners.set(type, new Set())
      listeners.get(type)!.add(fn)
    },
    removeEventListener: (type: string, fn: () => void) => {
      listeners.get(type)?.delete(fn)
    },
    createGain: () => makeGain(),
    createAnalyser: () => ({ connect: vi.fn(), disconnect: vi.fn() }),
    createBufferSource: () => ({
      start: vi.fn(),
      connect: vi.fn(),
      stop: vi.fn(),
      disconnect: vi.fn(),
      onended: () => {},
    }),
    createBuffer: (_c: number, n: number, hz: number) => ({
      duration: n / hz,
      getChannelData: () => new Float32Array(n),
    }),
  }
  const player = new PcmPlayer(context as unknown as AudioContext, vi.fn(), onStateChange)
  expect(player.suspended).toBe(true)
  player.push(new Uint8Array([0, 0, 1, 0]).buffer, 1)
  expect(resume).toHaveBeenCalledOnce()
  context.state = 'running'
  for (const fn of listeners.get('statechange') ?? []) fn()
  expect(player.suspended).toBe(false)
  expect(onStateChange).toHaveBeenCalledWith('running')
  player.close()
  expect(listeners.get('statechange')?.size).toBe(0)
})
