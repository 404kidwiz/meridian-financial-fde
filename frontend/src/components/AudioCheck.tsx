import { useEffect, useRef, useState } from "react";
import { AudioLines, Mic, Volume2, X } from "lucide-react";
import { Dialog } from "./ui";

export function AudioCheck() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        className="link check-audio"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        <AudioLines /> Check audio
      </button>
      {open && <AudioDialog onClose={() => setOpen(false)} />}
    </>
  );
}

function AudioDialog({ onClose }: { onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(
    "Choose a test before starting your call.",
  );
  const meter = useRef<HTMLMeterElement>(null);
  const cleanup = useRef<() => void>(undefined);
  useEffect(() => () => cleanup.current?.(), []);

  async function check(mic: boolean) {
    if (cleanup.current) return;
    let audio: AudioContext | undefined;
    let stream: MediaStream | undefined;
    let frame = 0;
    let timeout: number | undefined;

    function stop() {
      cancelAnimationFrame(frame);
      clearTimeout(timeout);
      stream?.getTracks().forEach((track) => track.stop());
      void audio?.close();
      cleanup.current = undefined;
    }
    function finish(result: string) {
      if (cleanup.current !== stop) return;
      stop();
      if (meter.current) meter.current.value = 0;
      setBusy(false);
      setMessage(result);
    }

    cleanup.current = stop;
    setBusy(true);
    setMessage(
      mic ? "Allow microphone access to check input." : "Playing a soft tone…",
    );
    try {
      audio = new AudioContext();
      await audio.resume();
      if (cleanup.current !== stop) return;
      if (!mic) {
        const tone = audio.createOscillator();
        const gain = audio.createGain();
        const now = audio.currentTime;
        gain.gain.setValueAtTime(0, now);
        gain.gain.linearRampToValueAtTime(0.06, now + 0.04);
        gain.gain.linearRampToValueAtTime(0, now + 0.45);
        tone.connect(gain).connect(audio.destination);
        tone.onended = () =>
          finish("No sound? Check your volume and output device.");
        tone.start(now);
        tone.stop(now + 0.45);
        return;
      }
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: { ideal: 1 },
        },
      });
      // The permission prompt may outlive the dialog.
      if (cleanup.current !== stop) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const analyser = audio.createAnalyser();
      audio.createMediaStreamSource(stream).connect(analyser);
      stream.getAudioTracks()[0].onended = () =>
        finish("Microphone disconnected. Try another input.");
      const samples = new Float32Array(analyser.fftSize);
      let heard = false;
      setMessage("Speak now. The mic will stop in 8 seconds.");
      function measure() {
        if (!meter.current) return;
        analyser.getFloatTimeDomainData(samples);
        const rms = Math.sqrt(
          samples.reduce((sum, n) => sum + n * n, 0) / samples.length,
        );
        meter.current.value = Math.min(1, rms * 8);
        if (!heard && rms > 0.01) {
          heard = true;
          setMessage("Mic input detected. The test will stop automatically.");
        }
        frame = requestAnimationFrame(measure);
      }
      measure();
      timeout = window.setTimeout(
        () =>
          finish(
            heard
              ? "Mic input detected. The mic is off."
              : "No input detected. Check your microphone and try again.",
          ),
        8000,
      );
    } catch (error) {
      finish(
        !mic
          ? "Audio output unavailable. Try another browser."
          : error instanceof DOMException && error.name === "NotAllowedError"
            ? "Allow microphone access in your browser settings and try again."
            : "Microphone unavailable. Check your input device and permissions.",
      );
    }
  }

  return (
    <Dialog title="Check audio" className="modal audio-check" onClose={onClose}>
      <div className="row">
        <h2>Check audio</h2>
        <button aria-label="Close audio check" onClick={onClose}>
          <X />
        </button>
      </div>
      <p className="muted">
        This test stays on your device. Nothing is recorded or sent.
      </p>
      <div className="call-options">
        <button
          className="secondary"
          disabled={busy}
          onClick={() => check(false)}
        >
          <Volume2 /> Play test tone
        </button>
        <button
          className="secondary"
          disabled={busy}
          onClick={() => check(true)}
        >
          <Mic /> Test mic
        </button>
      </div>
      <meter aria-label="Microphone level" ref={meter} />
      <p role="status">{message}</p>
    </Dialog>
  );
}
