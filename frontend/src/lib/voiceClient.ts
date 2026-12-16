import { EchoGate, ECHO_TAIL_MS } from './echoGate'
import { LookupFeedback } from './lookupFeedback'
import { PcmPlayer } from './pcmPlayer'

export type VoiceState =
  | 'idle'
  | 'connecting'
  | 'greeting'
  | 'listening'
  | 'user_speaking'
  | 'thinking'
  | 'speaking'
  | 'interrupted'
  | 'muted'
  | 'paused_for_verification'
  | 'reconnecting'
  | 'unavailable'

interface Options {
  sessionId: string
  token: string
  onEvent: (event: Record<string, any>) => void
  onState: (state: VoiceState, reason?: string) => void
  onLevel: (value: number) => void
  onLookup?: (dependency?: string) => void
  onHold?: (held: boolean) => void
  onSessionExpired?: () => void
}

const secureDemoHint = 'Open the secure demo link or localhost in a browser that supports voice.'

// Live normally sends the first ~second of 24 kHz PCM16 in a short burst.
// Prime by samples, not a fixed sleep. A slow first syllable needs more runway.
const FAST_START_MS = 360
const START_MS = 900
const MAX_PRIME_MS = 980

function startupError(error: unknown) {
  switch (error instanceof DOMException ? error.name : '') {
    case 'NotAllowedError':
      return 'Microphone access was denied. Allow it in site and system settings, then retry.'
    case 'NotFoundError':
      return 'No microphone found. Connect a microphone and retry.'
    case 'NotReadableError':
      return 'Another app may be using your microphone. Close it or switch microphones and retry.'
    case 'SecurityError':
      return secureDemoHint
    default:
      return 'Could not start voice. Check your microphone and connection.'
  }
}

export class VoiceClient {
  private socket?: WebSocket
  private context?: AudioContext
  private player?: PcmPlayer
  private stream?: MediaStream
  private sourceNode?: MediaStreamAudioSourceNode
  private capture?: AudioWorkletNode
  private meter?: number
  private timeout?: number
  private interruptTimer?: number
  private tailTimer?: number
  private welcome?: ArrayBuffer
  private welcomeRequest?: AbortController
  private protectedPlayback = false
  private voiceInterrupt = false
  private workletLoaded = false
  private epoch = 0
  private connection = 0
  private ready = false
  private retried = false
  private muted = false
  private paused = false
  private manual = false
  private held = false
  private typing = false
  private state: VoiceState = 'idle'
  private generation = -1
  private flushed = -1
  private preservedGeneration?: number
  private audio = false
  private audioScheduled = false
  private opening: ArrayBuffer[] = []
  private openingBytes = 0
  private openingSince = 0
  private openingTimer?: number
  private complete = false
  private level = 0
  private lastLevel = -1
  private backlogSince?: number
  private turnStarted = 0
  private waitTone = false
  private echo = new EchoGate()
  private feedback = new LookupFeedback(
    (dependency) => this.callbacks.onLookup?.(dependency),
    // Only chime in push-to-talk with a closed mic.
    () =>
      this.waitTone &&
      this.manual &&
      !this.recording &&
      this.ready &&
      !this.muted &&
      !this.paused &&
      !this.typing
        ? this.context
        : undefined,
  )

  constructor(private callbacks: Options) {}

  private clearInterruptTimer() {
    if (this.interruptTimer !== undefined) {
      clearTimeout(this.interruptTimer)
      this.interruptTimer = undefined
    }
  }

  private setHeld(next: boolean) {
    if (this.held === next) return
    this.held = next
    this.callbacks.onHold?.(next)
  }

  private emitLevel(value: number) {
    const clamped = Math.min(1, Math.max(0, value))
    if (clamped === this.lastLevel) return
    this.lastLevel = clamped
    this.callbacks.onLevel(clamped)
  }

  private transition(state: VoiceState, reason?: string) {
    if (state !== 'interrupted') this.clearInterruptTimer()
    this.state = state
    const playing = state === 'speaking' || state === 'greeting'
    const override = this.muted && !playing ? 'muted' : state
    this.callbacks.onState(this.paused ? 'paused_for_verification' : this.ready ? override : state, reason)
  }

  private send(type: string, data: Record<string, unknown> = {}) {
    if (this.socket?.readyState === WebSocket.OPEN)
      this.socket.send(JSON.stringify({ type, ...data }))
  }

  private get recording() {
    return (
      this.ready &&
      !this.muted &&
      !this.paused &&
      !this.typing &&
      !this.protectedPlayback &&
      (!this.manual || this.held)
    )
  }

  private gate() {
    this.feedback.silence()
    this.epoch++
    this.level = 0
    this.echo.idle()
    this.capture?.port.postMessage(this.recording ? this.epoch : 0)
    for (const track of this.stream?.getTracks() ?? []) track.enabled = this.recording
    this.emitLevel(0)
  }

  // Fetch the optional local greeting alongside mic and socket setup. Never
  // wait for it on ready or let late audio interrupt a customer's first turn.
  private async loadWelcome(url: string) {
    const request = (this.welcomeRequest = new AbortController())
    try {
      const response = await fetch(url, {
        signal: request.signal,
        mode: 'same-origin',
        // Raw PCM16 has no header. Reject HTML fallbacks or damaged audio.
        integrity: 'sha256-vuN75f8AjL1SPfKQc2qdEs7vQZ9UDV0AwKBUGwc32vo=',
      })
      if (!response.ok) return
      const pcm = await response.arrayBuffer()
      if (!request.signal.aborted && pcm.byteLength && pcm.byteLength % 2 === 0)
        this.welcome = pcm
    } catch {
      // Cancellation or an unavailable greeting must not fail a call.
    }
  }

  private clearWelcome() {
    this.welcomeRequest?.abort()
    this.welcomeRequest = undefined
    this.welcome = undefined
  }

  async start(welcomeUrl?: string) {
    if (this.context) return
    if (welcomeUrl) void this.loadWelcome(welcomeUrl)
    this.retried = false
    await this.connect()
  }

  // A gap between PCM packets is not the end of a turn. Wait for both
  // turn_complete and device queue drain, then discard the room echo tail.
  private playbackDone() {
    if (!this.protectedPlayback) return this.transition('listening')
    clearTimeout(this.tailTimer)
    this.tailTimer = window.setTimeout(() => {
      this.tailTimer = undefined
      this.protectedPlayback = false
      this.gate()
      this.transition('listening')
    }, ECHO_TAIL_MS)
  }

  private protectPlayback(protect: boolean) {
    if (this.protectedPlayback === protect) return
    this.protectedPlayback = protect
    this.gate()
  }

  private async connect() {
    const id = ++this.connection
    this.transition(this.retried ? 'reconnecting' : 'connecting')
    try {
      if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) {
        this.fail(secureDemoHint)
        return
      }
      const context =
        this.context && this.context.state !== 'closed'
          ? this.context
          : (this.context = new AudioContext())
      await context.resume()
      if (id !== this.connection) return
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: { ideal: 1 },
        },
      })
      if (id !== this.connection) {
        stream.getTracks().forEach((track) => track.stop())
        return
      }
      this.stream = stream
      this.gate()
      stream.getTracks().forEach((track) => {
        track.onended = () => {
          if (id === this.connection) this.fail('Microphone disconnected.')
        }
      })
      if (!this.workletLoaded) {
        await context.audioWorklet.addModule('/capture-worklet.js')
        if (id !== this.connection) return
        this.workletLoaded = true
      }
      const capture = (this.capture = new AudioWorkletNode(context, 'capture-pcm16'))
      this.sourceNode = context.createMediaStreamSource(stream)
      this.sourceNode.connect(capture)
      capture.connect(context.destination) // worklet outputs silence
      this.player = new PcmPlayer(
        context,
        (generation) => {
          if (id !== this.connection || generation !== this.generation) return
          if (this.state === 'greeting' || this.complete) this.playbackDone()
        },
        () => {
          this.backlogSince = undefined
        },
      )
      const url = new URL(
        '/ws/voice/' + encodeURIComponent(this.callbacks.sessionId),
        location.href,
      )
      url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
      const socket = (this.socket = new WebSocket(url))
      let opened = false
      socket.binaryType = 'arraybuffer'
      this.deadline(id)
      socket.onopen = () => {
        opened = true
        if (id === this.connection)
          this.send('authenticate', { token: this.callbacks.token, paused: this.paused })
      }
      socket.onmessage = ({ data }) => {
        if (id !== this.connection) return
        if (data instanceof ArrayBuffer) this.play(data)
        else this.receive(JSON.parse(data))
      }
      socket.onclose = ({ code }) => {
        if (id !== this.connection) return
        if (code === 4401) {
          this.fail('The demo session ended. Start a new session to continue.')
          this.callbacks.onSessionExpired?.()
        } else if (code === 4403) this.fail(secureDemoHint)
        // Browsers can mask a rejected origin during the handshake as 1006.
        else if (this.retried && !opened && code === 1006)
          this.fail('Check your connection. ' + secureDemoHint)
        else if (this.retried || code === 1000 || code >= 4000) this.fail('Voice connection ended.')
        else {
          this.release({ keepContext: true })
          this.retried = true
          void this.connect()
        }
      }
      capture.port.onmessage = ({ data }) => {
        if (id !== this.connection || data.epoch !== this.epoch || !this.recording) return
        this.level = data.rms
        if (socket.readyState !== WebSocket.OPEN) return
        // Push-to-talk is an explicit turn and already stopped playback.
        const frames = this.manual
          ? [data.pcm]
          : this.echo.process(
              data.pcm,
              data.rms,
              this.player?.playing ?? false,
              this.player?.level() ?? 0,
              performance.now(),
            )
        for (const pcm of frames) {
          if (socket.bufferedAmount > 32000)
            return this.fail('The connection is too slow for voice.')
          socket.send(pcm)
        }
      }
      this.meter = window.setInterval(() => {
        if (id !== this.connection || !this.ready || this.paused) return
        const value = this.player?.playing ? this.player.level() : this.recording ? this.level : 0
        this.emitLevel(value * 5)
      }, 50)
      window.addEventListener('keydown', this.key)
      window.addEventListener('keyup', this.key)
      window.addEventListener('blur', this.unhold)
    } catch (error) {
      if (id !== this.connection) return
      this.fail(startupError(error))
    }
  }

  private deadline(id: number) {
    clearTimeout(this.timeout)
    this.timeout = window.setTimeout(() => {
      if (id === this.connection && !this.ready) this.fail('Voice setup timed out.')
    }, 25000)
  }

  private play(pcm: ArrayBuffer) {
    if (!pcm.byteLength || !this.player || !this.audio || !this.ready || this.paused || this.typing)
      return
    if (this.audioScheduled) return this.schedule(pcm)
    if (!this.openingBytes) {
      this.openingSince = performance.now()
      this.openingTimer = window.setTimeout(() => this.startOpening(), MAX_PRIME_MS)
    }
    this.opening.push(pcm)
    this.openingBytes += pcm.byteLength
    // Start sooner when the stream delivers audio at 3x real time.
    // A single packet cannot establish a delivery rate.
    const elapsed = performance.now() - this.openingSince
    const targetMs =
      this.opening.length < 2 ? START_MS : Math.min(START_MS, Math.max(FAST_START_MS, elapsed * 3))
    if (this.openingBytes >= targetMs * 48) this.startOpening()
  }

  private clearOpening() {
    clearTimeout(this.openingTimer)
    this.openingTimer = undefined
    this.opening = []
    this.openingBytes = 0
  }

  private startOpening() {
    if (!this.openingBytes) return
    const bytes = new Uint8Array(this.openingBytes)
    let offset = 0
    for (const packet of this.opening) {
      bytes.set(new Uint8Array(packet), offset)
      offset += packet.byteLength
    }
    this.clearOpening()
    this.schedule(bytes.buffer)
  }

  private schedule(pcm: ArrayBuffer) {
    if (!this.player) return
    const scheduledAt = this.player.push(pcm, this.generation)
    if (!this.audioScheduled && scheduledAt !== undefined && this.context) {
      const now = performance.now()
      this.audioScheduled = true
      this.send('metrics', {
        generation: this.generation,
        first_scheduled_ms: now - this.turnStarted,
        // Software timing only. This excludes device output and acoustic latency.
        playback_schedule_ms:
          now - this.openingSince + Math.max(0, scheduledAt - this.context.currentTime) * 1000,
      })
    }
    if (this.player.suspended) {
      this.backlogSince = undefined
    } else if (this.player.queuedMs > 12000) {
      this.backlogSince ??= performance.now()
      if (performance.now() - this.backlogSince > 1500)
        this.fail('Playback fell behind. Start a new call.')
    } else this.backlogSince = undefined
  }

  private canPreserve(generation: unknown) {
    return (
      typeof generation === 'number' &&
      generation === this.generation &&
      generation > this.flushed &&
      !this.complete &&
      !this.audio &&
      !this.audioScheduled &&
      !this.typing &&
      !this.paused
    )
  }

  private receive(event: Record<string, any>) {
    const { type, generation, role, phase } = event
    if (type === 'ready') {
      if (this.ready) return
      clearTimeout(this.timeout)
      const resume =
        this.preservedGeneration === event.preserve_generation &&
        this.canPreserve(event.preserve_generation)
      if (this.preservedGeneration !== undefined && !resume) this.flush()
      this.preservedGeneration = undefined
      this.ready = true
      if (this.paused) this.send('verification', { paused: true })
      const welcome = this.welcome
      this.clearWelcome()
      if (welcome?.byteLength && !this.typing && !this.paused && !this.muted && !resume) {
        // Local greeting only. No model turn, session revision or latency sample.
        this.protectPlayback(true)
        this.transition('greeting')
        this.player?.push(welcome, this.generation)
      } else {
        this.gate()
        this.transition(this.typing || resume ? 'thinking' : 'listening')
      }
    } else if (type === 'status' && phase === 'reconnecting') {
      this.ready = false
      this.setHeld(false)
      if (this.canPreserve(event.preserve_generation)) {
        this.preservedGeneration = this.generation
        this.feedback.clear()
      } else this.flush()
      this.gate()
      this.transition('reconnecting')
      this.deadline(this.connection)
    } else if (type === 'error' && event.scope === 'connection') {
      this.fail(event.message || 'Voice connection failed.')
      return
    } else if (!this.ready && type !== 'interrupt_flush') {
      // A failed provider reconnect may still deliver the verified answer as text.
      // Never advance the turn or arm playback while the microphone is gated.
      if (generation !== this.preservedGeneration || !this.canPreserve(generation)) return
      if (type === 'turn_complete' && event.text_only === true) this.flush()
      else if (type !== 'transcript_final' || role !== 'assistant') return
    } else if (typeof generation === 'number') {
      if (
        generation < this.generation ||
        (generation <= this.flushed && type !== 'interrupt_flush')
      )
        return
      if (generation > this.generation) {
        this.flush()
        this.generation = generation
        this.turnStarted = performance.now()
      }
      if (type === 'interrupt_flush') {
        // Stop has already flushed this generation. Its acknowledgement
        // must not reopen the microphone during the speaker echo tail.
        if (generation === this.flushed && this.tailTimer !== undefined)
          return this.callbacks.onEvent(event)
        const id = this.connection
        this.flush()
        if (this.ready) {
          this.transition('interrupted')
          this.interruptTimer = window.setTimeout(() => {
            this.interruptTimer = undefined
            if (id === this.connection && this.state === 'interrupted') {
              this.transition(this.typing ? 'thinking' : 'listening')
            }
          }, 120)
        }
      } else if (this.paused || this.typing) return
      else if (type === 'status') {
        this.feedback.status(phase, event.dependency)
        if (phase === 'pending' && !this.audio && !this.complete) this.transition('thinking')
      } else if (
        type === 'calculation' ||
        type === 'pending_action' ||
        type === 'error' ||
        (role === 'assistant' && type.startsWith('transcript_'))
      ) {
        this.feedback.clear()
      } else if (role === 'customer' && type.startsWith('transcript_') && !this.audio) {
        this.transition(type === 'transcript_final' ? 'thinking' : 'user_speaking')
      } else if (type === 'audio_start') {
        this.feedback.clear()
        this.audio = true
        this.protectPlayback(!this.voiceInterrupt && !this.manual)
        this.transition('speaking')
      } else if (type === 'audio_end') {
        this.startOpening()
      } else if (type === 'turn_complete') {
        this.feedback.clear()
        this.startOpening()
        if (this.audioScheduled && this.player)
          this.send('metrics', { generation, playback_gap_ms: this.player.maxGapMs })
        this.complete = true
        this.audio = false
        if (!this.player?.playing) this.playbackDone()
      }
    }
    this.callbacks.onEvent(event)
  }

  private flush(keepProtected = false) {
    this.clearOpening()
    clearTimeout(this.tailTimer)
    this.tailTimer = undefined
    this.preservedGeneration = undefined
    this.clearInterruptTimer()
    this.feedback.clear(false)
    const now = performance.now()
    const gap = this.player?.maxGapMs ?? 0
    const queued = this.player?.flush() ?? 0
    if (
      (queued > 0 || (this.audioScheduled && !this.complete && gap > 0)) &&
      this.state !== 'greeting'
    )
      this.send('metrics', {
        generation: this.generation,
        queue_depth_ms: queued,
        playback_gap_ms: gap,
        flush_ms: performance.now() - now,
      })
    this.flushed = this.generation
    this.complete = this.audioScheduled = this.audio = false
    this.backlogSince = undefined
    if (!keepProtected) this.protectPlayback(false)
    this.emitLevel(0)
  }

  interrupt() {
    if (!this.ready || this.paused) return
    if (this.state === 'greeting') {
      this.flush(true)
      this.playbackDone()
      return
    }
    const fading = this.protectedPlayback && this.audioScheduled
    this.flush(fading)
    this.send('interrupt')
    if (fading) this.transition('interrupted')
    this.playbackDone()
  }

  textStarted() {
    this.clearWelcome()
    this.typing = true
    this.flush()
    this.gate()
    if (this.ready) this.transition('thinking')
  }

  textDone(generation?: number) {
    this.typing = false
    this.generation = Math.max(this.generation, generation ?? -1)
    this.flushed = this.generation
    this.gate()
    if (this.ready) this.transition('listening')
  }

  setPaused(paused: boolean) {
    if (this.paused === paused) return
    this.setHeld(false)
    this.paused = paused
    if (paused) this.flush()
    this.gate()
    this.send('verification', { paused })
    if (this.ready) this.transition('listening')
  }

  setMuted(muted: boolean) {
    if (muted) this.unhold()
    this.muted = muted
    this.gate()
    this.transition(this.state)
  }

  setWaitTone(enabled: boolean) {
    this.waitTone = this.manual && enabled
    if (!this.waitTone) this.feedback.silence()
  }

  setVoiceInterrupt(enabled: boolean) {
    this.voiceInterrupt = enabled
    if (this.state === 'speaking' && this.tailTimer === undefined)
      this.protectPlayback(!enabled && !this.manual)
  }

  setPushToTalk(manual: boolean) {
    this.unhold()
    this.manual = manual
    this.setVoiceInterrupt(this.voiceInterrupt)
    if (!manual) this.setWaitTone(false)
    this.gate()
  }

  hold(pressed: boolean) {
    if (
      pressed === this.held ||
      (pressed && (!this.ready || !this.manual || this.muted || this.paused || this.typing))
    )
      return
    this.setHeld(pressed)
    if (pressed) this.flush()
    this.send('push_to_talk', { active: pressed })
    this.gate()
    if (pressed) this.transition('listening')
  }

  private unhold = () => this.hold(false)
  private key = (event: KeyboardEvent) => {
    if (event.code !== 'Space' || !this.manual || event.repeat || this.paused || this.muted) return
    if (event.type === 'keyup' && this.held) return this.unhold()
    if (
      (event.target as Element)?.closest?.(
        'button,input,textarea,select,a,summary,[role="log"],[role="tabpanel"],[contenteditable],[role="dialog"],dialog',
      )
    )
      return
    if (event.type === 'keydown') {
      event.preventDefault()
      this.hold(true)
    }
  }

  private release({ keepContext = false }: { keepContext?: boolean } = {}) {
    this.connection++
    this.clearWelcome()
    this.ready = false
    this.setHeld(false)
    this.lastLevel = -1
    clearInterval(this.meter)
    clearTimeout(this.timeout)
    this.clearInterruptTimer()
    window.removeEventListener('keydown', this.key)
    window.removeEventListener('keyup', this.key)
    window.removeEventListener('blur', this.unhold)
    this.flush()
    this.echo.idle()
    this.socket?.close()
    this.socket = undefined
    this.stream?.getTracks().forEach((track) => track.stop())
    this.stream = undefined
    this.sourceNode?.disconnect?.()
    this.sourceNode = undefined
    this.capture?.disconnect()
    this.capture?.port.close()
    this.capture = undefined
    this.player?.close()
    this.player = undefined
    if (!keepContext) {
      this.workletLoaded = false
      void this.context?.close()
      this.context = undefined
    }
  }

  private fail(reason: string) {
    this.release()
    this.transition('unavailable', reason)
  }

  end() {
    this.send('stop')
    this.release()
    this.voiceInterrupt = false
    this.typing = this.muted = this.manual = this.paused = this.waitTone = false
    this.transition('idle')
  }
}
