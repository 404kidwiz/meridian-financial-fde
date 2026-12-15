import { expect, test } from 'vitest'
import { ECHO_TAIL_MS, EchoGate } from './echoGate'

const frame = () => new ArrayBuffer(640)
// A speech-like envelope from the assistant's playback.
const envelope = (n: number) => 0.2 + 0.6 * Math.abs(Math.sin(n / 3))

function playEcho(gate: EchoGate, frames: number, coupling = 0.2, start = 0) {
  const sent: ArrayBuffer[] = []
  const history: number[] = []
  for (let n = 0; n < frames; n++) {
    const output = envelope(start + n)
    history.push(output)
    // The microphone hears the playback two frames (40 ms) later.
    const echo = coupling * (history[history.length - 3] ?? 0)
    sent.push(...gate.process(frame(), echo, true, output, (start + n) * 20))
  }
  return sent
}

test('frames pass straight through when nothing is playing', () => {
  const gate = new EchoGate()
  const pcm = frame()
  expect(gate.process(pcm, 0.4, false, 0, 0)).toEqual([pcm])
})

test('speech-like echo from the speaker never opens the gate, even at playback onset', () => {
  const gate = new EchoGate()
  expect(playEcho(gate, 150)).toEqual([])
  expect(gate.opens).toBe(0)
  expect(gate.echoCoupling).toBeLessThan(0.25)
})

test('a real interruption opens the gate and replays its onset', () => {
  const gate = new EchoGate()
  playEcho(gate, 100)
  const sent: ArrayBuffer[] = []
  for (let n = 0; n < 10; n++) {
    const output = envelope(100 + n)
    const user = 0.25 // Customer speaking over the reply.
    sent.push(...gate.process(frame(), 0.2 * output + user, true, output, (100 + n) * 20))
  }
  expect(gate.opens).toBe(1)
  // The 200 ms ring (including the onset) is replayed together, then every later frame passes.
  expect(sent.length).toBe(15)
})

test('quiet frames below the floor never count as speech', () => {
  const gate = new EchoGate()
  for (let n = 0; n < 50; n++) {
    expect(gate.process(frame(), 0.009, true, 0.0001, n * 20)).toEqual([])
  }
  expect(gate.opens).toBe(0)
})

test('the echo tail is held briefly after playback ends, then frames pass', () => {
  const gate = new EchoGate()
  playEcho(gate, 50)
  const lastPlaying = 49 * 20
  expect(gate.process(frame(), 0.02, false, 0, lastPlaying + ECHO_TAIL_MS - 20)).toEqual([])
  const pcm = frame()
  expect(gate.process(pcm, 0.02, false, 0, lastPlaying + ECHO_TAIL_MS)).toEqual([pcm])
})
