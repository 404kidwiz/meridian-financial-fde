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

test('idle clears held PCM, warm votes, refs, and active tail so pre-pause frames never replay', () => {
  const gate = new EchoGate()
  playEcho(gate, 60)
  const prePause: ArrayBuffer[] = []
  for (let n = 0; n < 4; n++) {
    const pcm = frame()
    prePause.push(pcm)
    const output = envelope(60 + n)
    expect(gate.process(pcm, 0.2 * output + 0.3, true, output, (60 + n) * 20)).toEqual([])
  }
  const lastPlaying = 63 * 20
  gate.idle()

  // Immediately after idle (within 300 ms of prior playback), active tail is cleared
  // and a single post-resume frame passes alone without releasing pre-pause PCM.
  const resumeQuiet = frame()
  const outAfterStop = gate.process(resumeQuiet, 0.25, false, 0, lastPlaying + 40)
  expect(outAfterStop).toEqual([resumeQuiet])
  for (const old of prePause) expect(outAfterStop).not.toContain(old)

  // Warm up 4 votes again, idle, then resume while playback is still active:
  // a single loud frame must NOT combine with the 4 pre-pause votes to open.
  playEcho(gate, 60, 0.2, 100)
  const prePause2: ArrayBuffer[] = []
  for (let n = 0; n < 4; n++) {
    const pcm = frame()
    prePause2.push(pcm)
    const output = envelope(160 + n)
    expect(gate.process(pcm, 0.2 * output + 0.3, true, output, (160 + n) * 20)).toEqual([])
  }
  gate.idle()
  const postResume: ArrayBuffer[] = []
  const firstPost = frame()
  postResume.push(firstPost)
  expect(gate.process(firstPost, 0.6, true, 0.5, 164 * 20)).toEqual([])
  expect(gate.opens).toBe(0)
  const sent: ArrayBuffer[] = []
  for (let n = 1; n < 5; n++) {
    const pcm = frame()
    postResume.push(pcm)
    sent.push(...gate.process(pcm, 0.6, true, 0.5, (164 + n) * 20))
  }
  expect(gate.opens).toBe(1)
  expect(sent).toEqual(postResume)
  for (const old of prePause2) expect(sent).not.toContain(old)
})

test.each([220, 240, 260, 280])(
  'tail onset at +%i ms preserves candidate speech with 200 ms pre-roll without replaying echo',
  (onsetMs) => {
    // Case 1: Echo continues at 0.02 until onset, then 0.20 speech begins.
    // Every speech frame from onset onward must be preserved with zero echo replay.
    const gateWithEchoTail = new EchoGate()
    const playbackFrames: ArrayBuffer[] = []
    for (let n = 0; n < 100; n++) {
      const pcm = frame()
      playbackFrames.push(pcm)
      expect(gateWithEchoTail.process(pcm, 0.02, true, 0.12, n * 20)).toEqual([])
    }
    const lastPlaying = 99 * 20
    const echoTailFrames: ArrayBuffer[] = []
    for (let dt = 20; dt < onsetMs; dt += 20) {
      const pcm = frame()
      echoTailFrames.push(pcm)
      expect(gateWithEchoTail.process(pcm, 0.02, false, 0, lastPlaying + dt)).toEqual([])
    }
    const speechFrames: ArrayBuffer[] = []
    const sent: ArrayBuffer[] = []
    for (let dt = onsetMs; dt <= 400; dt += 20) {
      const pcm = frame()
      speechFrames.push(pcm)
      sent.push(...gateWithEchoTail.process(pcm, 0.2, false, 0, lastPlaying + dt))
    }
    expect(sent).toEqual(speechFrames)
    for (const echoPcm of [...playbackFrames, ...echoTailFrames]) {
      expect(sent).not.toContain(echoPcm)
    }

    // Case 2: Clean quiet tail before onset -> preserves up to 200 ms pre-roll + onset,
    // still never replaying playback frames.
    const gateWithQuietTail = new EchoGate()
    const playbackFrames2: ArrayBuffer[] = []
    for (let n = 0; n < 100; n++) {
      const pcm = frame()
      playbackFrames2.push(pcm)
      expect(gateWithQuietTail.process(pcm, 0.02, true, 0.12, n * 20)).toEqual([])
    }
    const quietTailFrames: ArrayBuffer[] = []
    for (let dt = 20; dt < onsetMs; dt += 20) {
      const pcm = frame()
      quietTailFrames.push(pcm)
      expect(gateWithQuietTail.process(pcm, 0.002, false, 0, lastPlaying + dt)).toEqual([])
    }
    const speechFrames2: ArrayBuffer[] = []
    const sentAtCutoff: ArrayBuffer[] = []
    const sentAll: ArrayBuffer[] = []
    for (let dt = onsetMs; dt <= 400; dt += 20) {
      const pcm = frame()
      speechFrames2.push(pcm)
      const out = gateWithQuietTail.process(pcm, 0.2, false, 0, lastPlaying + dt)
      if (dt === ECHO_TAIL_MS) sentAtCutoff.push(...out)
      sentAll.push(...out)
    }
    // At the 300 ms cutoff, clean pre-roll + candidate onset fills the 200 ms (10-frame) ring.
    expect(sentAtCutoff).toHaveLength(10)
    for (const speechPcm of speechFrames2) expect(sentAll).toContain(speechPcm)
    for (const playbackPcm of playbackFrames2) expect(sentAll).not.toContain(playbackPcm)
  },
)

test('echo-only tail never replays held echo frames at the 300 ms cutoff', () => {
  const gate = new EchoGate()
  const held: ArrayBuffer[] = []
  for (let n = 0; n < 100; n++) {
    const pcm = frame()
    held.push(pcm)
    expect(gate.process(pcm, 0.02, true, 0.12, n * 20)).toEqual([])
  }
  const lastPlaying = 99 * 20
  for (let dt = 20; dt < ECHO_TAIL_MS; dt += 20) {
    const pcm = frame()
    held.push(pcm)
    expect(gate.process(pcm, 0.02, false, 0, lastPlaying + dt)).toEqual([])
  }
  const cutoffPcm = frame()
  expect(gate.process(cutoffPcm, 0.02, false, 0, lastPlaying + ECHO_TAIL_MS)).toEqual([cutoffPcm])
  expect(gate.opens).toBe(0)
})

function rms(samples: Float32Array, start = 0, end = samples.length) {
  let sum = 0
  for (let i = start; i < end; i++) sum += samples[i] * samples[i]
  return Math.sqrt(sum / (end - start))
}

/**
 * Generates a realistic 48 kHz speech-shaped playback signal with multi-formant
 * syllables, sharp attacks/releases, and inter-word pauses.
 */
function synthesizeSpeech48k(speechFrames: number) {
  const sampleRate = 48000
  const frameSamples = 960 // 20 ms at 48 kHz
  const totalSamples = speechFrames * frameSamples
  const signal = new Float32Array(totalSamples)
  for (let i = 0; i < totalSamples; i++) {
    const t = i / sampleRate
    // Phrase pattern with syllable bursts (4.5 Hz) and 180 ms pauses every 0.85 s.
    const phrasePos = t % 0.85
    const inWord = phrasePos < 0.67
    const syllPhase = (t * 4.5) % 1
    const attack = Math.min(1, syllPhase / 0.08)
    const release = Math.min(1, (1 - syllPhase) / 0.18)
    const syllable = Math.max(0, Math.min(attack, release)) * (0.45 + 0.55 * Math.sin(Math.PI * syllPhase))
    const wordAmp = inWord ? 0.35 + 0.45 * Math.abs(Math.sin(t * 2.1)) : 0
    const env = wordAmp * syllable
    const carrier =
      0.52 * Math.sin(2 * Math.PI * (165 + 25 * Math.sin(2 * Math.PI * 1.3 * t)) * t) +
      0.28 * Math.sin(2 * Math.PI * 520 * t) +
      0.14 * Math.sin(2 * Math.PI * 1450 * t) +
      0.06 * Math.sin(2 * Math.PI * 2650 * t)
    signal[i] = env * carrier
  }
  return signal
}

function simulate48kOutputAnd16kMic(
  playback48k: Float32Array,
  totalFrames: number,
  delayMs: number,
  scale: number,
  callerSpeech?: { startFrame: number; frames: number; amplitude: number },
) {
  const frameSamples48 = 960
  const meterSamples48 = 512
  const delaySamples48 = delayMs * 48
  const micFrame16k = new Float32Array(320)
  const steps: { playing: boolean; output: number; mic: number; now: number }[] = []

  for (let n = 0; n < totalFrames; n++) {
    const start48 = n * frameSamples48
    const end48 = start48 + frameSamples48
    const playing = start48 < playback48k.length
    const output = playing ? rms(playback48k, end48 - meterSamples48, end48) : 0

    // Downsample delayed 48 kHz playback to 16 kHz by 3-sample averaging (matching capture-worklet.js).
    for (let j = 0; j < 320; j++) {
      const base = start48 + j * 3 - delaySamples48
      let avg = 0
      for (let k = 0; k < 3; k++) {
        const idx = base + k
        if (idx >= 0 && idx < playback48k.length) avg += playback48k[idx]
      }
      let sample = scale * (avg / 3)
      if (
        callerSpeech &&
        n >= callerSpeech.startFrame &&
        n < callerSpeech.startFrame + callerSpeech.frames
      ) {
        const t = (n * 320 + j) / 16000
        sample +=
          callerSpeech.amplitude *
          (0.65 * Math.sin(2 * Math.PI * 210 * t) + 0.35 * Math.sin(2 * Math.PI * 780 * t))
      }
      micFrame16k[j] = sample
    }
    steps.push({ playing, output, mic: rms(micFrame16k), now: n * 20 })
  }
  return steps
}

const SCALES = [0, 0.01, 0.02, 0.05, 0.1, 0.2] as const
const DELAYS_MS = [40, 80, 120] as const

test.each(
  SCALES.flatMap((scale) => DELAYS_MS.map((delayMs) => [Math.round(scale * 100), scale, delayMs] as const)),
)(
  '48 kHz 512-sample speech playback at %i%% scale and %i ms delay never self-opens through the full tail',
  (_pct, scale, delayMs) => {
    const playback48k = synthesizeSpeech48k(200) // 4.0 s speech-shaped playback
    const tailFrames = ECHO_TAIL_MS / 20 // 15 frames = 300 ms
    const steps = simulate48kOutputAnd16kMic(playback48k, 200 + tailFrames, delayMs, scale)
    const gate = new EchoGate()
    const sentDuringEcho: ArrayBuffer[] = []

    for (let n = 0; n < steps.length; n++) {
      const { playing, output, mic, now } = steps[n]
      const pcm = frame()
      const out = gate.process(pcm, mic, playing, output, now)
      if (n < 200 + tailFrames - 1) sentDuringEcho.push(...out)
      else expect(out).toEqual([pcm])
    }

    expect(gate.opens).toBe(0)
    expect(sentDuringEcho).toEqual([])
  },
)

test.each(
  [0.1, 0.2].flatMap((scale) =>
    DELAYS_MS.map((delayMs) => [Math.round(scale * 100), scale, delayMs] as const),
  ),
)(
  'real caller barge-in still opens over 48 kHz speech playback at %i%% scale and %i ms delay',
  (_pct, scale, delayMs) => {
    const playback48k = synthesizeSpeech48k(180)
    const steps = simulate48kOutputAnd16kMic(playback48k, 180, delayMs, scale, {
      startFrame: 120,
      frames: 15,
      amplitude: 0.45,
    })
    const gate = new EchoGate()
    const sentBeforeSpeech: ArrayBuffer[] = []
    const sentDuringSpeech: ArrayBuffer[] = []

    for (let n = 0; n < steps.length; n++) {
      const { playing, output, mic, now } = steps[n]
      const out = gate.process(frame(), mic, playing, output, now)
      if (n < 120) sentBeforeSpeech.push(...out)
      else sentDuringSpeech.push(...out)
    }

    expect(sentBeforeSpeech).toEqual([])
    expect(gate.opens).toBe(1)
    // Opens on the caller overlap, replays 200 ms onset ring, and passes remaining speech frames.
    expect(sentDuringSpeech.length).toBeGreaterThanOrEqual(15)
  },
)

test.each([
  [0, 0.1, 40],
  [0, 0.1, 80],
  [0, 0.1, 120],
  [0.01, 0.2, 40],
  [0.01, 0.2, 80],
  [0.01, 0.2, 120],
] as const)(
  'consecutive replies switching leak %s -> %s at %i ms delay across 400 ms silence never self-open',
  (firstScale, secondScale, delayMs) => {
    const playback1 = synthesizeSpeech48k(150)
    const playback2 = synthesizeSpeech48k(150)
    const gapFrames = 20 // 400 ms silence between replies (> 300 ms tail triggers idle)
    const tailFrames = ECHO_TAIL_MS / 20
    const steps1 = simulate48kOutputAnd16kMic(playback1, 150 + gapFrames, delayMs, firstScale)
    const steps2 = simulate48kOutputAnd16kMic(playback2, 150 + tailFrames, delayMs, secondScale)
    const gate = new EchoGate()

    for (let n = 0; n < steps1.length; n++) {
      const { playing, output, mic, now } = steps1[n]
      gate.process(frame(), mic, playing, output, now)
    }
    expect(gate.opens).toBe(0)

    const offsetMs = steps1.length * 20
    const sentDuringReply2: ArrayBuffer[] = []
    for (let n = 0; n < steps2.length; n++) {
      const { playing, output, mic, now } = steps2[n]
      const pcm = frame()
      const out = gate.process(pcm, mic, playing, output, offsetMs + now)
      if (n < 150 + tailFrames - 1) sentDuringReply2.push(...out)
      else expect(out).toEqual([pcm])
    }

    expect(gate.opens).toBe(0)
    expect(sentDuringReply2).toEqual([])
  },
)

test.each(DELAYS_MS)(
  'consecutive reply after headset turn still allows early caller barge-in and tail onset at %i ms delay',
  (delayMs) => {
    // Reply 1: headset (0% leak) followed by 400 ms silence -> idle().
    const playback1 = synthesizeSpeech48k(120)
    const gapFrames = 20 // 400 ms
    const steps1 = simulate48kOutputAnd16kMic(playback1, 120 + gapFrames, delayMs, 0)
    const gateBarge = new EchoGate()
    for (const { playing, output, mic, now } of steps1) {
      gateBarge.process(frame(), mic, playing, output, now)
    }
    expect(gateBarge.opens).toBe(0)

    // Reply 2 (barge-in): 10% speaker leak with caller speech overlapping early (frame 25 = 500 ms).
    const playback2 = synthesizeSpeech48k(120)
    const steps2 = simulate48kOutputAnd16kMic(playback2, 120, delayMs, 0.1, {
      startFrame: 25,
      frames: 15,
      amplitude: 0.45,
    })
    const offsetMs = steps1.length * 20
    const sentBefore: ArrayBuffer[] = []
    const sentDuring: ArrayBuffer[] = []
    for (let n = 0; n < steps2.length; n++) {
      const { playing, output, mic, now } = steps2[n]
      const out = gateBarge.process(frame(), mic, playing, output, offsetMs + now)
      if (n < 25) sentBefore.push(...out)
      else sentDuring.push(...out)
    }
    expect(sentBefore).toEqual([])
    expect(gateBarge.opens).toBe(1)
    expect(sentDuring.length).toBeGreaterThanOrEqual(15)

    // Reply 2 (tail onset): after headset Reply 1 + 400 ms silence, Reply 2 plays 100 frames
    // at 0.12 output / 0.02 mic and caller begins 0.20 speech at +240 ms after playback ends.
    const gateTail = new EchoGate()
    for (const { playing, output, mic, now } of steps1) {
      gateTail.process(frame(), mic, playing, output, now)
    }
    for (let n = 0; n < 100; n++) {
      expect(gateTail.process(frame(), 0.02, true, 0.12, offsetMs + n * 20)).toEqual([])
    }
    const lastPlaying = offsetMs + 99 * 20
    const tailEcho: ArrayBuffer[] = []
    for (let dt = 20; dt < 240; dt += 20) {
      const pcm = frame()
      tailEcho.push(pcm)
      expect(gateTail.process(pcm, 0.02, false, 0, lastPlaying + dt)).toEqual([])
    }
    const speechFrames: ArrayBuffer[] = []
    const sentTail: ArrayBuffer[] = []
    for (let dt = 240; dt <= 400; dt += 20) {
      const pcm = frame()
      speechFrames.push(pcm)
      sentTail.push(...gateTail.process(pcm, 0.2, false, 0, lastPlaying + dt))
    }
    expect(sentTail).toEqual(speechFrames)
    for (const echoPcm of tailEcho) expect(sentTail).not.toContain(echoPcm)
  },
)
