import { test, expect, vi, afterEach } from 'vitest'
import { VoiceClient, type VoiceState } from './voiceClient'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

function fixture() {
  vi.useFakeTimers()
  const states: VoiceState[] = []
  const events = vi.fn()
  const lookup = vi.fn()
  const tone = {
    frequency: { value: 0 },
    connect: vi.fn(),
    disconnect: vi.fn(),
    start: vi.fn(),
    stop: vi.fn(),
    onended: () => {},
  }
  const track = { stop: vi.fn(), enabled: true }
  const capture = {
    port: { postMessage: vi.fn(), onmessage: (_data: unknown) => {}, close: vi.fn() },
    connect: vi.fn(),
    disconnect: vi.fn(),
  }
  const source = {
    connect: vi.fn(),
    disconnect: vi.fn(),
    start: vi.fn(),
    stop: vi.fn(),
    onended: () => {},
  }
  const connect = vi.fn()
  const contexts: FakeAudio[] = []
  class FakeAudio {
    state = 'running'
    createOscillator = () => tone
    createGain = () => ({
      gain: {
        value: 1,
        cancelScheduledValues: vi.fn(),
        setValueAtTime: vi.fn(),
        linearRampToValueAtTime: vi.fn(),
      },
      connect: vi.fn(),
      disconnect: vi.fn(),
    })
    resume = vi.fn()
    close = vi.fn()
    audioWorklet = { addModule: vi.fn() }
    createMediaStreamSource = () => ({ connect, disconnect: vi.fn() })
    createAnalyser = () => ({
      connect,
      disconnect: vi.fn(),
      getFloatTimeDomainData: vi.fn(),
    })
    createBufferSource = () => source
    createBuffer = (_c: number, n = 2, hz = 24000) => ({
      getChannelData: () => new Float32Array(n),
      duration: n / hz,
    })
    currentTime = 1
    constructor() {
      contexts.push(this)
    }
  }
  class FakeSocket {
    static OPEN = 1
    readyState = 1
    bufferedAmount = 0
    send = vi.fn()
    close = vi.fn()
    onopen = () => {}
    onclose = (_ev: { code: number }) => {}
    onmessage = (_data: unknown) => {}
    constructor(public url: URL) {
      sockets.push(this)
    }
  }
  const sockets: FakeSocket[] = []
  const getUserMedia = vi.fn().mockResolvedValue({ getTracks: () => [track] })
  const onLevel = vi.fn()
  const onHold = vi.fn()
  vi.stubGlobal('WebSocket', FakeSocket)
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } })
  vi.stubGlobal('location', { href: 'http://localhost:5173/' })
  vi.stubGlobal('AudioContext', FakeAudio)
  vi.stubGlobal(
    'AudioWorkletNode',
    class {
      constructor() {
        return capture
      }
    },
  )
  vi.stubGlobal(
    'window',
    Object.assign(new EventTarget(), { setTimeout, setInterval, AudioWorkletNode }),
  )
  const client = new VoiceClient({
    sessionId: 'demo',
    token: 'secret',
    onLevel,
    onHold,
    onState: (s) => states.push(s),
    onEvent: events,
    onLookup: lookup,
  })
  return {
    client,
    states,
    events,
    sockets,
    contexts,
    track,
    source,
    capture,
    getUserMedia,
    lookup,
    tone,
    onLevel,
    onHold,
  }
}

test('authenticate before capture, flush all playback and reject stale audio and state changes', async () => {
  const { client, states, sockets, track, source, capture } = fixture()
  await client.start()
  const ws = sockets[0]
  const send = (payload: object) =>
    ws.onmessage({ data: payload instanceof ArrayBuffer ? payload : JSON.stringify(payload) })
  ws.onopen()
  expect(ws.url.href).toBe('ws://localhost:5173/ws/voice/demo')
  expect(JSON.parse(ws.send.mock.calls[0][0]).token).toBe('secret')
  expect(track.enabled).toBe(false)
  send({ type: 'ready' })
  expect(track.enabled).toBe(true)
  vi.advanceTimersByTime(30000)
  expect(states.at(-1)).toBe('listening')
  const epoch = capture.port.postMessage.mock.calls.at(-1)?.[0]
  const frame = { data: { epoch, pcm: new ArrayBuffer(640), rms: 0.25 } }
  capture.port.onmessage(frame)
  expect(ws.send).toHaveBeenLastCalledWith(frame.data.pcm)
  send({ type: 'audio_start', generation: 1 })
  send(new ArrayBuffer(4))
  const ended = source.onended
  send({ type: 'interrupt_flush', generation: 1 })
  send({ type: 'audio_start', generation: 1 })
  send(new ArrayBuffer(4))
  expect(source.start).toHaveBeenCalledOnce()
  expect(source.stop).toHaveBeenCalledOnce()
  expect(track.enabled).toBe(true)
  send({ type: 'audio_start', generation: 2 })
  send(new ArrayBuffer(4))
  send({ type: 'turn_complete', generation: 2 })
  ended()
  expect(states.at(-1)).toBe('speaking')
  source.onended()
  expect(states.at(-1)).toBe('listening')
  client.setPaused(true)
  expect(track.enabled).toBe(false)
  const count = ws.send.mock.calls.length
  capture.port.onmessage(frame)
  expect(ws.send).toHaveBeenCalledTimes(count)
  send({ type: 'status', phase: 'reconnecting' })
  send({ type: 'ready' })
  expect(states.at(-1)).toBe('paused_for_verification')
  client.setPaused(false)
  client.setPushToTalk(true)
  expect(track.enabled).toBe(false)
  client.hold(true)
  expect(track.enabled).toBe(true)
  client.setMuted(true)
  expect(track.enabled).toBe(false)
  client.hold(true)
  expect(track.enabled).toBe(false)
  client.end()
  send({ type: 'ready' })
  expect(states.at(-1)).toBe('idle')
  expect(track.stop).toHaveBeenCalledOnce()
  expect(ws.close).toHaveBeenCalledOnce()
})

test('denied microphone keeps voice unavailable and never starts the socket', async () => {
  const { client, getUserMedia, sockets, states } = fixture()
  getUserMedia.mockRejectedValueOnce(new DOMException('Denied', 'NotAllowedError'))
  await client.start()
  expect(states).toEqual(['connecting', 'unavailable'])
  expect(sockets).toHaveLength(0)
})

async function connected() {
  const f = fixture()
  await f.client.start()
  const ws = f.sockets[0]
  const send = (data: object) => ws.onmessage({ data: JSON.stringify(data) })
  const status = (phase: string, generation = 1, dependency = 'payments') =>
    send({ type: 'status', phase, dependency, generation })
  send({ type: 'ready' })
  return { ...f, send, ws, status }
}

test('a slow lookup has one local cue outside the real reply audio clock', async () => {
  const { client, send, status, lookup, track, source, tone, ws } = await connected()
  client.setPushToTalk(true)
  client.setWaitTone(true)
  status('pending')
  vi.advanceTimersByTime(149)
  expect(lookup).not.toHaveBeenCalled()
  status('pending')
  vi.advanceTimersByTime(1)
  expect(lookup).toHaveBeenCalledWith('payments')
  expect(tone.start).toHaveBeenCalledOnce()
  expect(tone.stop).toHaveBeenCalledWith(1.09)
  expect(track.enabled).toBe(false)
  expect(ws.send).not.toHaveBeenCalled()
  expect(source.start).not.toHaveBeenCalled()
  status('pending', 1, 'loans')
  status('complete')
  expect(lookup).toHaveBeenLastCalledWith('loans')
  send({ type: 'audio_start', generation: 1 })
  expect(tone.disconnect).toHaveBeenCalledOnce()
  expect(lookup).toHaveBeenLastCalledWith(undefined)
  ws.onmessage({ data: new ArrayBuffer(4) })
  expect(source.start).toHaveBeenCalledOnce()
  const metric = JSON.parse(ws.send.mock.calls[0][0])
  expect(metric).toMatchObject({ type: 'metrics', generation: 1, playback_schedule_ms: 0 })
  expect(metric.first_scheduled_ms).toBeGreaterThanOrEqual(150)
  status('pending')
  expect(tone.start).toHaveBeenCalledOnce()
  client.end()
})

test('brief status, deadline, interruption and reconnect suppress stale prompts', async () => {
  const { client, send, status, lookup, tone } = await connected()
  client.setPushToTalk(true)
  client.setWaitTone(true)
  status('pending')
  status('complete')
  vi.advanceTimersByTime(150)
  status('pending', 2)
  status('deadline', 2)
  vi.advanceTimersByTime(150)
  status('pending', 3)
  send({ type: 'interrupt_flush', generation: 3 })
  status('pending', 3)
  vi.advanceTimersByTime(150)
  status('pending', 4)
  send({ type: 'calculation', generation: 4 })
  vi.advanceTimersByTime(150)
  status('pending', 5)
  send({ type: 'status', phase: 'reconnecting' })
  vi.advanceTimersByTime(150)
  expect(lookup).not.toHaveBeenCalled()
  expect(tone.start).not.toHaveBeenCalled()
  client.end()
})

test('no cue on an open mic or without opt-in, and barge-in disconnects before capture', async () => {
  const { client, status, track, tone, lookup } = await connected()
  client.setWaitTone(true)
  status('pending')
  vi.advanceTimersByTime(150)
  expect(lookup).toHaveBeenCalledWith('payments')
  expect(track.enabled).toBe(true)
  client.setPushToTalk(true)
  status('pending', 2)
  vi.advanceTimersByTime(150)
  expect(tone.start).not.toHaveBeenCalled()
  client.setWaitTone(true)
  status('pending', 3)
  vi.advanceTimersByTime(150)
  expect(tone.start).toHaveBeenCalledOnce()
  tone.disconnect.mockImplementation(() => expect(track.enabled).toBe(false))
  client.hold(true)
  expect(tone.disconnect).toHaveBeenCalledOnce()
  expect(track.enabled).toBe(true)
  expect(lookup).toHaveBeenLastCalledWith(undefined)
  client.end()
})

test('interrupt_flush holds interrupted state for 120 ms before returning to listening', async () => {
  const { client, send, states } = await connected()
  send({ type: 'audio_start', generation: 1 })
  expect(states.at(-1)).toBe('speaking')
  send({ type: 'interrupt_flush', generation: 1 })
  expect(states.at(-1)).toBe('interrupted')
  vi.advanceTimersByTime(119)
  expect(states.at(-1)).toBe('interrupted')
  vi.advanceTimersByTime(1)
  expect(states.at(-1)).toBe('listening')
  client.end()
})

test('automatic reconnect reuses unlocked AudioContext and only closes on end', async () => {
  const { client, sockets, contexts, getUserMedia, states } = await connected()
  expect(getUserMedia).toHaveBeenCalledWith({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
      channelCount: { ideal: 1 },
    },
  })
  expect(contexts).toHaveLength(1)
  const ctx = contexts[0]
  expect(ctx.audioWorklet.addModule).toHaveBeenCalledOnce()

  // Simulate unexpected socket drop (abnormal close 1006)
  sockets[0].onclose({ code: 1006 })
  await vi.waitFor(() => expect(sockets).toHaveLength(2))
  expect(states).toContain('reconnecting')
  expect(contexts).toHaveLength(1)
  expect(ctx.close).not.toHaveBeenCalled()
  expect(ctx.audioWorklet.addModule).toHaveBeenCalledOnce()

  sockets[1].onmessage({ data: JSON.stringify({ type: 'ready' }) })
  expect(states.at(-1)).toBe('listening')

  client.end()
  expect(ctx.close).toHaveBeenCalledOnce()
})

test('suspended AudioContext does not trigger 12s backlog disconnect and idle meter skips duplicate 0s', async () => {
  const { client, send, ws, contexts, states, onLevel, onHold } = await connected()
  // Idle meter should not spam onLevel(0) at 20 fps
  const levelCalls = onLevel.mock.calls.length
  vi.advanceTimersByTime(1000)
  expect(onLevel).toHaveBeenCalledTimes(levelCalls)

  // PTT hold emits onHold
  client.setPushToTalk(true)
  client.hold(true)
  expect(onHold).toHaveBeenLastCalledWith(true)
  client.hold(false)
  expect(onHold).toHaveBeenLastCalledWith(false)

  // Large backlog while OS has suspended AudioContext must not fail the call
  contexts[0].state = 'suspended'
  send({ type: 'audio_start', generation: 1 })
  // Push >12s of 24kHz PCM16 (24000 * 2 * 13 = 624000 bytes)
  ws.onmessage({ data: new ArrayBuffer(624000) })
  vi.advanceTimersByTime(2000)
  ws.onmessage({ data: new ArrayBuffer(4800) })
  expect(states.at(-1)).not.toBe('unavailable')
  client.end()
})
