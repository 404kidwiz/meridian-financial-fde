import { test, expect, vi, afterEach } from 'vitest'
import { VoiceClient, type VoiceState } from './voiceClient'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

function fixture() {
  vi.useFakeTimers()
  const states: VoiceState[] = []
  const reasons: (string | undefined)[] = []
  const onSessionExpired = vi.fn()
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
    onState: (s, reason) => {
      states.push(s)
      reasons.push(reason)
    },
    onSessionExpired,
    onEvent: events,
    onLookup: lookup,
  })
  return {
    client,
    states,
    reasons,
    onSessionExpired,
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
  send(new ArrayBuffer(48000))
  const ended = source.onended
  send({ type: 'interrupt_flush', generation: 1 })
  send({ type: 'audio_start', generation: 1 })
  send(new ArrayBuffer(48000))
  expect(source.start).toHaveBeenCalledOnce()
  expect(source.stop).toHaveBeenCalledOnce()
  expect(track.enabled).toBe(true)
  send({ type: 'audio_start', generation: 2 })
  send(new ArrayBuffer(48000))
  send({ type: 'turn_complete', generation: 2 })
  ended()
  expect(states.at(-1)).toBe('speaking')
  source.onended()
  vi.advanceTimersByTime(300)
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

test.each([
  ['NotAllowedError', 'Microphone access was denied'],
  ['NotFoundError', 'No microphone found'],
  ['NotReadableError', 'Another app'],
  ['SecurityError', 'secure demo'],
  ['UnknownError', 'Could not start voice'],
])('%s gives specific guidance without opening a socket', async (name, hint) => {
  const { client, getUserMedia, sockets, states, reasons, contexts } = fixture()
  getUserMedia.mockRejectedValueOnce(new DOMException('Private device detail', name))
  await client.start()
  expect(states).toEqual(['connecting', 'unavailable'])
  expect(reasons.at(-1)).toContain(hint)
  expect(reasons.at(-1)).not.toContain('Private device detail')
  expect(contexts[0].close).toHaveBeenCalledOnce()
  expect(sockets).toHaveLength(0)
})

test.each([
  [4401, 'session ended', 1],
  [4403, 'secure demo', 0],
  [4400, 'connection ended', 0],
] as const)(
  'close %i releases the mic and never reconnects with stale auth',
  async (code, hint, expired) => {
    const { client, sockets, track, reasons, onSessionExpired } = fixture()
    await client.start()
    sockets[0].onclose({ code })
    sockets[0].onclose({ code: 4401 })
    expect(reasons.at(-1)).toContain(hint)
    expect(track.stop).toHaveBeenCalledOnce()
    expect(onSessionExpired).toHaveBeenCalledTimes(expired)
    expect(sockets).toHaveLength(1)
  },
)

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

test('recovery gates capture and playback until ready resumes the same silent turn', async () => {
  const { client, status, send, track, ws, source, states, lookup, events } = await connected()
  status('pending', 4)
  vi.advanceTimersByTime(150)
  expect(lookup).toHaveBeenLastCalledWith('payments')
  send({ type: 'status', phase: 'reconnecting', preserve_generation: 4 })
  expect(track.enabled).toBe(false)
  expect(lookup).toHaveBeenLastCalledWith(undefined)
  events.mockClear()
  send({ type: 'audio_start', generation: 4 })
  ws.onmessage({ data: new ArrayBuffer(48000) })
  send({ type: 'transcript_final', generation: 5, role: 'assistant' })
  expect(events).not.toHaveBeenCalled()
  expect(states.at(-1)).toBe('reconnecting')
  expect(source.start).not.toHaveBeenCalled()
  send({ type: 'ready', preserve_generation: 4 })
  expect(track.enabled).toBe(true)
  expect(states.at(-1)).toBe('thinking')
  ws.onmessage({ data: new ArrayBuffer(48000) })
  expect(source.start).not.toHaveBeenCalled()
  send({ type: 'audio_start', generation: 4 })
  ws.onmessage({ data: new ArrayBuffer(48000) })
  expect(source.start).toHaveBeenCalledOnce()
  expect(states.at(-1)).toBe('speaking')
  send({ type: 'turn_complete', generation: 4 })
  source.onended()
  vi.advanceTimersByTime(300)
  expect(states.at(-1)).toBe('listening')
  client.end()
})

test('failed recovery admits only a verified final answer and text-only completion once', async () => {
  const { client, send, status, events, states, track } = await connected()
  status('pending', 2)
  send({ type: 'status', phase: 'reconnecting', preserve_generation: 2 })
  events.mockClear()
  const answer = { type: 'transcript_final', generation: 2, role: 'assistant', text: 'Answer' }
  const complete = { type: 'turn_complete', generation: 2, text_only: true }
  send({ ...answer, role: 'customer' })
  send({ ...answer, type: 'transcript_partial' })
  send({ ...answer, generation: 1 })
  send({ ...complete, text_only: false })
  send(answer)
  send(complete)
  send(answer)
  send(complete)
  expect(events.mock.calls).toEqual([[answer], [complete]])
  expect(track.enabled).toBe(false)
  expect(states.at(-1)).toBe('reconnecting')
  send({ type: 'error', scope: 'connection' })
  expect(states.at(-1)).toBe('unavailable')
  client.end()
})

test.each([2, undefined])(
  'a mismatched or missing ready marker (%s) retires the preserved turn',
  async (marker) => {
    const { client, status, send, states, events } = await connected()
    status('pending', 3)
    send({ type: 'status', phase: 'reconnecting', preserve_generation: 3 })
    send({ type: 'ready', preserve_generation: marker })
    events.mockClear()
    send({ type: 'audio_start', generation: 3 })
    expect(events).not.toHaveBeenCalled()
    expect(states.at(-1)).toBe('listening')
    client.end()
  },
)

test.each(['obsolete', 'string', 'audio', 'complete', 'interrupted', 'typed', 'paused'])(
  'recovery rejects invalid preservation (%s)',
  async (scenario) => {
    const { client, send, status, events, states, source, ws } = await connected()
    status('pending', 3)
    if (scenario === 'audio') send({ type: 'audio_start', generation: 3 })
    if (scenario === 'complete') send({ type: 'turn_complete', generation: 3 })
    const marker = scenario === 'obsolete' ? 2 : scenario === 'string' ? '3' : 3
    send({ type: 'status', phase: 'reconnecting', preserve_generation: marker })
    if (scenario === 'interrupted') send({ type: 'interrupt_flush', generation: 3 })
    if (scenario === 'typed') {
      client.textStarted()
      client.textDone(4)
    }
    if (scenario === 'paused') {
      client.setPaused(true)
      client.setPaused(false)
    }
    events.mockClear()
    send({ type: 'transcript_final', generation: 3, role: 'assistant' })
    expect(events).not.toHaveBeenCalled()
    send({ type: 'ready', preserve_generation: 3 })
    send({ type: 'audio_start', generation: 3 })
    ws.onmessage({ data: new ArrayBuffer(48000) })
    expect(source.start).not.toHaveBeenCalled()
    expect(states.at(-1)).toBe('listening')
    client.end()
  },
)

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
  ws.onmessage({ data: new ArrayBuffer(48000) })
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

test('hands-free speaker echo during a reply is held until the customer clearly speaks', async () => {
  const { client, send, ws, capture } = await connected()
  client.setVoiceInterrupt(true)
  // The reply is playing at a steady level through the output meter.
  const meter = (client as any).player.meter
  meter.getFloatTimeDomainData.mockImplementation((samples: Float32Array) => samples.fill(0.5))
  send({ type: 'audio_start', generation: 1 })
  ws.onmessage({ data: new ArrayBuffer(48000) })
  const epoch = capture.port.postMessage.mock.calls.at(-1)?.[0]
  const frame = (rms: number) => ({ data: { epoch, pcm: new ArrayBuffer(640), rms } })
  const before = ws.send.mock.calls.length
  for (let n = 0; n < 40; n++) capture.port.onmessage(frame(0.1))
  expect(ws.send).toHaveBeenCalledTimes(before)
  for (let n = 0; n < 5; n++) capture.port.onmessage(frame(0.6))
  // The gate opens and replays its 200 ms onset ring in one burst.
  expect(ws.send.mock.calls.length - before).toBe(10)
  capture.port.onmessage(frame(0.6))
  expect(ws.send.mock.calls.length - before).toBe(11)
  client.end()
})

test('a second failed handshake explains how to reach the secure demo', async () => {
  const { client, sockets, reasons } = fixture()
  await client.start()
  sockets[0].onclose({ code: 1006 })
  await vi.waitFor(() => expect(sockets).toHaveLength(2))
  sockets[1].onclose({ code: 1006 })
  expect(reasons.at(-1)).toContain('secure demo')
  expect(sockets).toHaveLength(2)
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

test.each([
  'mute',
  'verification',
  'typing',
  'reconnect_status',
  'reconnect_socket',
  'manual_switch',
] as const)(
  'capture epoch reset on %s clears 4 warm votes, held PCM, refs, and active tail before resume',
  async (transition) => {
    const { client, send, ws, capture, sockets } = await connected()
    client.setVoiceInterrupt(true)
    const setOutput = (level: number) => {
      const meter = (client as any).player.meter
      meter.getFloatTimeDomainData.mockImplementation((samples: Float32Array) =>
        samples.fill(level),
      )
    }
    setOutput(0.5)
    send({ type: 'audio_start', generation: 1 })
    ws.onmessage({ data: new ArrayBuffer(48000) })

    const currentEpoch = () => capture.port.postMessage.mock.calls.at(-1)?.[0]
    let epoch = currentEpoch()
    const before = ws.send.mock.calls.length

    // Adapt coupling with 40 echo frames, then accumulate 4 warm speech votes (1 short of opening).
    for (let n = 0; n < 40; n++) {
      capture.port.onmessage({ data: { epoch, pcm: new ArrayBuffer(640), rms: 0.1 } })
    }
    const prePausePcm: ArrayBuffer[] = []
    for (let n = 0; n < 4; n++) {
      const pcm = new ArrayBuffer(640)
      prePausePcm.push(pcm)
      capture.port.onmessage({ data: { epoch, pcm, rms: 0.6 } })
    }
    expect(ws.send).toHaveBeenCalledTimes(before)

    let activeWs = ws
    if (transition === 'mute') {
      client.setMuted(true)
      vi.advanceTimersByTime(40)
      client.setMuted(false)
    } else if (transition === 'verification') {
      client.setPaused(true)
      vi.advanceTimersByTime(40)
      client.setPaused(false)
    } else if (transition === 'typing') {
      client.textStarted()
      vi.advanceTimersByTime(40)
      client.textDone(2)
    } else if (transition === 'reconnect_status') {
      send({ type: 'status', phase: 'reconnecting' })
      vi.advanceTimersByTime(40)
      send({ type: 'ready' })
    } else if (transition === 'reconnect_socket') {
      sockets[0].onclose({ code: 1006 })
      await vi.waitFor(() => expect(sockets).toHaveLength(2))
      activeWs = sockets[1]
      setOutput(0.5)
      vi.advanceTimersByTime(40)
      activeWs.onmessage({ data: JSON.stringify({ type: 'ready' }) })
    } else if (transition === 'manual_switch') {
      client.setPushToTalk(true)
      vi.advanceTimersByTime(40)
      client.setPushToTalk(false)
    }

    epoch = currentEpoch()
    expect(epoch).toBeGreaterThan(0)
    const sentBeforeResume = activeWs.send.mock.calls.length

    if (transition === 'mute' || transition === 'manual_switch') {
      // Playback is still active: 1 loud frame must NOT combine with the 4 pre-pause votes
      // to open the gate or release pre-pause PCM.
      const post1 = new ArrayBuffer(640)
      capture.port.onmessage({ data: { epoch, pcm: post1, rms: 0.6 } })
      expect(activeWs.send).toHaveBeenCalledTimes(sentBeforeResume)

      // 4 more loud frames (5 post-resume votes) open normally with ONLY post-resume frames.
      const postFrames = [post1]
      for (let n = 0; n < 4; n++) {
        const pcm = new ArrayBuffer(640)
        postFrames.push(pcm)
        capture.port.onmessage({ data: { epoch, pcm, rms: 0.6 } })
      }
      const sentPcm = activeWs.send.mock.calls
        .slice(sentBeforeResume)
        .map((call) => call[0])
        .filter((arg): arg is ArrayBuffer => arg instanceof ArrayBuffer)
      expect(sentPcm).toEqual(postFrames)
      for (const stale of prePausePcm) expect(sentPcm).not.toContain(stale)
    } else {
      // Playback was flushed/stopped and only 40 ms (< 300 ms tail) elapsed:
      // active tail must be cleared so the first post-resume frame passes straight through alone
      // and never releases any pre-pause PCM.
      const post1 = new ArrayBuffer(640)
      capture.port.onmessage({ data: { epoch, pcm: post1, rms: 0.6 } })
      const sentPcm = activeWs.send.mock.calls
        .slice(sentBeforeResume)
        .map((call) => call[0])
        .filter((arg): arg is ArrayBuffer => arg instanceof ArrayBuffer)
      expect(sentPcm).toEqual([post1])
      for (const stale of prePausePcm) expect(sentPcm).not.toContain(stale)
    }

    client.end()
  },
)

async function startWithWelcome(client: VoiceClient) {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({
      ok: true,
      arrayBuffer: async () => new ArrayBuffer(24000),
    }),
  )
  await client.start('/welcome.pcm')
}

test.each(['offline', 'missing', 'odd', 'empty'])(
  'an unavailable greeting (%s) never blocks listening',
  async (error) => {
    const { client, sockets, states, source, track } = fixture()
    const fetch = vi.fn(async () => {
      if (error === 'offline') throw new TypeError('offline')
      return {
        ok: error !== 'missing',
        arrayBuffer: async () => new ArrayBuffer(error === 'odd' ? 3 : error === 'empty' ? 0 : 8),
      }
    })
    vi.stubGlobal('fetch', fetch)
    await client.start('/welcome.pcm')
    expect(fetch).toHaveBeenCalledWith(
      '/welcome.pcm',
      expect.objectContaining({ mode: 'same-origin' }),
    )
    sockets[0].onmessage({ data: JSON.stringify({ type: 'ready' }) })
    expect(states.at(-1)).toBe('listening')
    expect(track.enabled).toBe(true)
    expect(source.start).not.toHaveBeenCalled()
    client.end()
  },
)

test.each(['ready', 'typing', 'end', 'failure'])(
  'cancel delayed greeting on %s and never replay it on a later call',
  async (reason) => {
    const { client, sockets, states, source, track } = fixture()
    let finish!: (pcm: ArrayBuffer) => void
    const pending = new Promise<ArrayBuffer>((resolve) => {
      finish = resolve
    })
    let signal!: AbortSignal
    vi.stubGlobal('fetch', async (_url: string, options: RequestInit) => {
      signal = options.signal!
      return { ok: true, arrayBuffer: () => pending }
    })
    await client.start('/welcome.pcm')
    expect(signal.aborted).toBe(false)
    const ready = () => sockets.at(-1)!.onmessage({ data: JSON.stringify({ type: 'ready' }) })
    if (reason === 'ready') {
      ready()
      expect(track.enabled).toBe(true)
    } else if (reason === 'typing') client.textStarted()
    else if (reason === 'failure') sockets[0].onclose({ code: 4400 })
    else client.end()
    expect(signal.aborted).toBe(true)
    if (reason === 'end' || reason === 'failure') await client.start()
    finish(new ArrayBuffer(24000))
    await pending
    ready()
    expect(states.at(-1)).toBe(reason === 'typing' ? 'thinking' : 'listening')
    expect(source.start).not.toHaveBeenCalled()
    client.end()
  },
)

test('one welcome per call, no capture or synthetic customer turn, even after reconnect', async () => {
  const { client, sockets, track, source, states, events } = fixture()
  await startWithWelcome(client)
  const send = (data: object) => sockets[0].onmessage({ data: JSON.stringify(data) })
  send({ type: 'ready' })
  expect(states.at(-1)).toBe('greeting')
  expect(track.enabled).toBe(false)
  expect(source.start).toHaveBeenCalledOnce()
  source.onended()
  vi.advanceTimersByTime(299)
  expect(track.enabled).toBe(false)
  vi.advanceTimersByTime(1)
  expect(track.enabled).toBe(true)
  expect(states.at(-1)).toBe('listening')
  send({ type: 'status', phase: 'reconnecting' })
  send({ type: 'ready' })
  expect(source.start).toHaveBeenCalledOnce()
  expect(events.mock.calls.some(([e]) => e.role === 'customer')).toBe(false)
  client.end()
})

test('speaker protection spans stream gaps, queued audio and the echo tail', async () => {
  const { client, source, capture, track, ws, states, send } = await connected()
  const epoch = capture.port.postMessage.mock.calls.at(-1)?.[0]
  const sound = { data: { epoch, pcm: new ArrayBuffer(640), rms: 0.9 } }
  send({ type: 'audio_start', generation: 1 })
  ws.onmessage({ data: new ArrayBuffer(48000) })
  source.onended()
  vi.advanceTimersByTime(450)
  expect(track.enabled).toBe(false)
  for (let i = 0; i < 24; i++) capture.port.onmessage(sound)
  ws.onmessage({ data: new ArrayBuffer(400) })
  send({ type: 'turn_complete', generation: 1 })
  expect(track.enabled).toBe(false)
  source.onended()
  vi.advanceTimersByTime(299)
  expect(track.enabled).toBe(false)
  vi.advanceTimersByTime(1)
  expect(states.at(-1)).toBe('listening')
  expect(track.enabled).toBe(true)
  capture.port.onmessage(sound)
  expect(ws.send).not.toHaveBeenCalledWith(sound.data.pcm)
  client.setVoiceInterrupt(true)
  send({ type: 'audio_start', generation: 2 })
  expect(track.enabled).toBe(true)
  client.end()
})

test('ending or typing during the welcome cancels it without unlocking capture later', async () => {
  const { client, sockets, track, source, states } = fixture()
  await startWithWelcome(client)
  sockets[0].onmessage({ data: JSON.stringify({ type: 'ready' }) })
  client.textStarted()
  expect(source.stop).toHaveBeenCalledOnce()
  client.end()
  vi.advanceTimersByTime(5000)
  expect(track.enabled).toBe(false)
  expect(states.at(-1)).toBe('idle')
})

test('skipping the local greeting keeps the echo tail gated without rotating Gemini', async () => {
  const { client, sockets, track, source, states } = fixture()
  await startWithWelcome(client)
  sockets[0].onmessage({ data: JSON.stringify({ type: 'ready' }) })
  client.interrupt()
  expect(source.stop).toHaveBeenCalledOnce()
  expect(track.enabled).toBe(false)
  expect(sockets[0].send).not.toHaveBeenCalled()
  vi.advanceTimersByTime(300)
  expect(states.at(-1)).toBe('listening')
  expect(track.enabled).toBe(true)
  client.end()
})

test.each([false, true])(
  'Stop protects the mic through speaker fade, completed=%s',
  async (done) => {
    const { client, send, ws, source, track, states } = await connected()
    send({ type: 'audio_start', generation: 1 })
    ws.onmessage({ data: new ArrayBuffer(48000) })
    if (done) send({ type: 'turn_complete', generation: 1 })
    client.interrupt()
    expect(source.stop).toHaveBeenCalledOnce()
    expect(track.enabled).toBe(false)
    if (!done) send({ type: 'interrupt_flush', source: 'client', generation: 1 })
    vi.advanceTimersByTime(299)
    expect(track.enabled).toBe(false)
    vi.advanceTimersByTime(1)
    expect(states.at(-1)).toBe('listening')
    expect(track.enabled).toBe(true)
    client.end()
  },
)

test('an uneven opening burst plays continuously and reports real startup delay', async () => {
  const { client, send, ws, track, contexts, source, states } = await connected()
  const packet = (at: number, duration: number) => {
    vi.advanceTimersByTime(at - Math.round((contexts[0].currentTime - 1) * 1000))
    contexts[0].currentTime = 1 + at / 1000
    ws.onmessage({ data: new ArrayBuffer(duration * 48) })
  }
  send({ type: 'audio_start', generation: 1 })
  // Replay the 294, 86 and 435 ms under-runs measured on the built-in browser.
  packet(0, 101)
  packet(395, 320)
  packet(801, 361)
  expect(source.start).not.toHaveBeenCalled()
  expect(track.enabled).toBe(false)
  contexts[0].currentTime = 1.98
  vi.advanceTimersByTime(179)
  expect(source.start).toHaveBeenCalledOnce()
  expect(source.start.mock.calls[0][0]).toBeCloseTo(1.98)
  expect(JSON.parse(ws.send.mock.calls[0][0]).playback_schedule_ms).toBeCloseTo(980)
  packet(1597, 320)
  expect(source.start.mock.calls[1][0]).toBeCloseTo(1.98 + 0.782)
  packet(1650, 240)
  expect(source.start.mock.calls[2][0]).toBeCloseTo(1.98 + 1.102)
  send({ type: 'turn_complete', generation: 1 })
  source.onended()
  vi.advanceTimersByTime(300)
  expect(states.at(-1)).toBe('listening')
  client.end()
})

test('a fast stream starts with enough queued samples without a fixed sleep', async () => {
  const { client, send, ws, source } = await connected()
  send({ type: 'audio_start', generation: 1 })
  for (const size of [240, 320]) {
    ws.onmessage({ data: new ArrayBuffer(size * 48) })
    vi.advanceTimersByTime(20)
  }
  expect(source.start).toHaveBeenCalledOnce()
  expect(JSON.parse(ws.send.mock.calls[0][0]).playback_schedule_ms).toBe(20)
  client.end()
})

test.each(['audio_end', 'turn_complete', 'deadline'])(
  'a short reply drains its opening buffer once at %s',
  async (boundary) => {
    const { client, send, ws, source } = await connected()
    send({ type: 'audio_start', generation: 1 })
    ws.onmessage({ data: new ArrayBuffer(240 * 48) })
    expect(source.start).not.toHaveBeenCalled()
    if (boundary === 'deadline') vi.advanceTimersByTime(1800)
    else send({ type: boundary, generation: 1 })
    expect(source.start).toHaveBeenCalledOnce()
    vi.advanceTimersByTime(2100)
    expect(source.start).toHaveBeenCalledOnce()
    client.end()
  },
)

test.each(['interrupt', 'generation', 'end', 'verification', 'typing', 'reconnect'])(
  'pending speech cannot survive %s',
  async (op) => {
    const { client, send, ws, source } = await connected()
    send({ type: 'audio_start', generation: 1 })
    ws.onmessage({ data: new ArrayBuffer(320 * 48) })
    if (op === 'interrupt') client.interrupt()
    if (op === 'generation') send({ type: 'audio_start', generation: 2 })
    if (op === 'end') client.end()
    if (op === 'verification') client.setPaused(true)
    if (op === 'typing') client.textStarted()
    if (op === 'reconnect') send({ type: 'status', phase: 'reconnecting' })
    send({ type: 'audio_end', generation: 1 })
    vi.advanceTimersByTime(2200)
    expect(source.start).not.toHaveBeenCalled()
    client.end()
  },
)

test('later starvation is measured separately and the following turn starts clean', async () => {
  const { client, send, ws, contexts } = await connected()
  for (const generation of [1, 2]) {
    send({ type: 'audio_start', generation })
    ws.onmessage({ data: new ArrayBuffer(48000) })
    contexts[0].currentTime += generation === 1 ? 1.25 : 0.1
    ws.onmessage({ data: new ArrayBuffer(4800) })
    send({ type: 'turn_complete', generation })
    const metric = JSON.parse(ws.send.mock.calls.at(-1)?.[0])
    expect(metric).toMatchObject({ generation, playback_gap_ms: generation === 1 ? 250 : 0 })
  }
  client.end()
})

test('steady 3x delivery starts at the second packet even after 100 ms', async () => {
  const { client, send, ws, source, contexts } = await connected()
  send({ type: 'audio_start', generation: 1 })
  ws.onmessage({ data: new ArrayBuffer(240 * 48) })
  vi.advanceTimersByTime(175)
  ws.onmessage({ data: new ArrayBuffer(320 * 48) })
  expect(source.start).toHaveBeenCalledOnce()
  expect(JSON.parse(ws.send.mock.calls[0][0]).playback_schedule_ms).toBe(175)
  contexts[0].currentTime += 0.72
  ws.onmessage({ data: new ArrayBuffer(320 * 48) })
  send({ type: 'interrupt_flush', generation: 1 })
  expect(JSON.parse(ws.send.mock.calls.at(-1)?.[0]).playback_gap_ms).toBeCloseTo(160)
  client.end()
})
