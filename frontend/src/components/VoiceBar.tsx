import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type Dispatch,
} from "react";
import {
  Mic,
  MicOff,
  Bell,
  Phone,
  PhoneOff,
  AudioLines,
  Square,
  Keyboard,
  Calculator,
  LoaderCircle,
  Route,
} from "lucide-react";
import { VoiceClient, type VoiceState } from "../lib/voiceClient";
import welcome from "../lib/welcome.pcm?url";
import { checking } from "../lib/format";
import type { Session, WireEvent } from "../lib/api";
import type { reducer } from "../state/session";
import { AudioCheck } from "./AudioCheck";
const names: Record<VoiceState, string> = {
  idle: "Talk to Meridian",
  connecting: "Connecting to Meridian…",
  greeting: "Hi, I’m Meridian. How can I help?",
  listening: "Listening",
  user_speaking: "Go ahead",
  thinking: "Preparing your answer",
  speaking: "Speaking · mic paused",
  interrupted: "Stopped",
  muted: "Muted",
  paused_for_verification: "Voice paused for verification",
  reconnecting: "Reconnecting…",
  unavailable: "Voice unavailable, keep typing",
};

export function useVoice(
  session: Session | undefined,
  dispatch: Dispatch<Parameters<typeof reducer>[1]>,
  onSessionExpired: () => void,
) {
  const [state, setState] = useState<VoiceState>("idle");
  const [reason, setReason] = useState<string>();
  const [lookup, setLookup] = useState<string>();
  const [held, setHeld] = useState(false);
  const client = useRef<VoiceClient | null>(null);
  const stateRef = useRef<VoiceState>("idle");
  const levels = useRef<(value: number) => void>(() => {});
  const start = () => {
    if (!session) return;
    if (client.current) {
      if (!["idle", "unavailable"].includes(stateRef.current)) return;
      client.current.end();
      client.current = null;
    }
    const sessionId = session.session_id;
    stateRef.current = "connecting";
    setReason(undefined);
    setLookup(undefined);
    setHeld(false);
    const connection = new VoiceClient({
      sessionId,
      token: session.token,
      onSessionExpired: () => {
        if (client.current === connection) onSessionExpired();
      },
      onEvent: (event) => {
        if (client.current === connection)
          dispatch({ type: "event", sessionId, event: event as WireEvent });
      },
      onState: (next, reason) => {
        if (client.current === connection) {
          stateRef.current = next;
          setState(next);
          setReason(reason);
        }
      },
      onLookup: (dependency) => {
        if (client.current === connection) setLookup(dependency);
      },
      onHold: (pressed) => {
        if (client.current === connection) setHeld(pressed);
      },
      onLevel: (v) => {
        if (client.current === connection) levels.current(v);
      },
    });
    client.current = connection;
    void connection.start(welcome);
  };
  const end = () => {
    client.current?.end();
    client.current = null;
    stateRef.current = "idle";
    setState("idle");
    setReason(undefined);
    setLookup(undefined);
    setHeld(false);
  };
  useEffect(
    () => () => {
      client.current?.end();
      client.current = null;
    },
    [],
  );
  const available = session?.capabilities.voice === "Live";
  return {
    start,
    end,
    client,
    levels,
    lookup,
    held,
    available,
    state: available ? state : ("unavailable" as VoiceState),
    reason: available ? reason : "Gemini Live is not configured for this demo.",
    active: !["idle", "unavailable"].includes(state),
  };
}

export function VoiceBar({
  voice,
  onStop,
  startGuide,
  disabled = false,
}: {
  voice: ReturnType<typeof useVoice>;
  onStop: () => void;
  startGuide?: () => void;
  disabled?: boolean;
}) {
  const { state, client, levels } = voice;
  const [mute, setMute] = useState(false);
  const [manual, setManual] = useState(false);
  const [voiceInterrupt, setVoiceInterrupt] = useState(false);
  const [tone, setTone] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [samples, record] = useState(Array<number>(39).fill(0));
  const [announcement, announce] = useState("");
  const lastControl = useRef<HTMLElement | null>(null);
  const startButton = useRef<HTMLButtonElement>(null);
  const controls = useRef<HTMLDivElement>(null);
  const [delayed, setDelayed] = useState(false);
  useEffect(() => {
    setDelayed(false);
    if (state !== "thinking" && state !== "connecting") return;
    const timer = setTimeout(() => setDelayed(true), 7000);
    return () => clearTimeout(timer);
  }, [state]);
  const connected = voice.active && state !== "connecting";
  useEffect(() => {
    levels.current = (v) => record((history) => [...history.slice(1), v]);
    return () => {
      levels.current = () => {};
    };
  }, [levels]);
  useEffect(() => {
    if (!connected) {
      setSeconds(0);
      setManual(false);
      setVoiceInterrupt(false);
      setTone(false);
      setMute(false);
      record(Array<number>(39).fill(0));
      return;
    }
    const start = Date.now();
    const timer = setInterval(
      () => setSeconds(Math.floor((Date.now() - start) / 1000)),
      1000,
    );
    return () => clearInterval(timer);
  }, [connected, voice.active]);
  const lookup = state === "thinking" ? voice.lookup : undefined;
  const hold = (v: boolean) => client.current?.hold(v);
  const paused = state === "paused_for_verification";
  const quiet = state === "idle" || state === "unavailable";
  const failed = state === "unavailable" && voice.available;
  const guidedWelcome = !voice.available && !!startGuide;
  const recovering = state === "reconnecting" || delayed;
  useLayoutEffect(() => {
    // Start, Skip, Stop and End disappear. Keep the next Tab in the call,
    // unless the user has already moved elsewhere (e.g. the composer).
    if (
      lastControl.current &&
      !lastControl.current.isConnected &&
      document.activeElement === document.body
    )
      (quiet ? startButton : controls).current?.focus();
  }, [state, quiet]);
  const previousState = useRef(state);
  useEffect(() => {
    const previous = previousState.current;
    previousState.current = state;
    // Keep the greeting and spoken answers clear of duplicate narration.
    if (state === "listening")
      announce(manual ? "Hold to talk." : "Meridian is listening.");
    else if (
      ["muted", "paused_for_verification", "reconnecting"].includes(state)
    )
      announce(names[state]);
    else if (state === "idle") {
      if (!["idle", "unavailable"].includes(previous)) announce("Call ended");
    } else announce("");
  }, [state, manual]);
  const typeInstead = () => {
    voice.end();
    if (voice.active) onStop();
    document.getElementById("message-meridian")?.focus();
  };
  const timer = [Math.floor(seconds / 60), seconds % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
  return (
    <div
      className={"call " + (quiet ? "quietcall" : "")}
      data-state={state}
      onFocusCapture={(event) => {
        lastControl.current = event.target;
      }}
    >
      <span className="sr" aria-live="polite">
        {announcement}
      </span>
      {quiet ? (
        <>
          <div className="bigmic">
            {guidedWelcome ? (
              <Route />
            ) : state === "idle" ? (
              <Mic />
            ) : (
              <MicOff />
            )}
          </div>
          <h2>{guidedWelcome ? "Plan an extra payment" : names[state]}</h2>
          {voice.reason && !guidedWelcome && (
            <p className="muted" role={failed ? "alert" : undefined}>
              {voice.reason}
            </p>
          )}
          {startGuide && !failed && (
            <p className="demo-intro">
              See how an extra payment could reduce interest or lower your
              monthly bill.
            </p>
          )}
          {(voice.available || startGuide) && (
            <div className="call-options">
              {voice.available && (
                <button
                  ref={startButton}
                  className="btn"
                  disabled={disabled}
                  onClick={voice.start}
                >
                  <Phone />
                  {state === "idle" ? "Start call" : "Retry call"}
                </button>
              )}
              {failed ? (
                <button className="secondary" onClick={typeInstead}>
                  <Keyboard /> Type instead
                </button>
              ) : (
                startGuide && (
                  <button
                    className={voice.available ? "secondary" : "btn"}
                    disabled={disabled}
                    onClick={startGuide}
                  >
                    <Calculator /> Compare loan options
                  </button>
                )
              )}
            </div>
          )}
          {guidedWelcome && (
            <small>
              <MicOff /> {names.unavailable}
            </small>
          )}
          {voice.available && <AudioCheck />}
        </>
      ) : (
        <>
          {state === "connecting" || state === "reconnecting" ? (
            <div className="bigmic connecting">
              <LoaderCircle />
            </div>
          ) : paused || mute ? (
            <div className="bigmic">
              <MicOff />
            </div>
          ) : (
            <div className="wave" aria-hidden="true">
              {samples.map((v, i) => (
                <i
                  key={i}
                  style={{
                    height:
                      ([
                        "greeting",
                        "listening",
                        "speaking",
                        "user_speaking",
                      ].includes(state)
                        ? Math.round(v * 96)
                        : 0) + 6,
                  }}
                />
              ))}
            </div>
          )}
          <div className="speaking">
            <span className="pill blue">
              {state === "speaking" || state === "greeting" ? (
                <AudioLines />
              ) : state === "muted" || state === "paused_for_verification" ? (
                <MicOff />
              ) : (
                <Mic />
              )}
              <span>
                {!lookup &&
                  (state === "speaking" && voiceInterrupt && !manual
                    ? "Speaking · talk to interrupt"
                    : names[state])}
                <span role="status">{lookup ? checking(lookup) : ""}</span>
              </span>
            </span>
            <span className="timer">{timer}</span>
          </div>
          <div
            className="controls"
            ref={controls}
            role="group"
            aria-label="Call controls"
            tabIndex={-1}
          >
            {(state === "speaking" || state === "greeting") && (
              <button
                className="compact"
                onClick={() => {
                  client.current?.interrupt();
                  if (state !== "greeting") onStop();
                }}
              >
                <Square />
                {state === "greeting" ? "Skip" : "Stop"}
              </button>
            )}
            <button
              className="compact"
              disabled={!connected}
              aria-pressed={mute}
              onClick={() => {
                setMute(!mute);
                client.current?.setMuted(!mute);
              }}
            >
              <MicOff />
              {mute ? "Unmute" : "Mute"}
            </button>
            <button
              className="compact red"
              onClick={() => {
                voice.end();
                onStop();
              }}
            >
              <PhoneOff />
              End
            </button>
          </div>
          <div className="controls">
            <button
              className="compact"
              disabled={!connected}
              aria-pressed={manual}
              onClick={() => {
                setManual(!manual);
                setTone(false);
                client.current?.setPushToTalk(!manual);
              }}
            >
              <Keyboard />
              Push-to-talk: {manual ? "On" : "Off"}
            </button>
            {!manual && (
              <button
                className="compact"
                disabled={!connected}
                aria-pressed={voiceInterrupt}
                title="Use headphones to talk over replies. Leave off on speakers to avoid echo."
                onClick={() => {
                  setVoiceInterrupt(!voiceInterrupt);
                  client.current?.setVoiceInterrupt(!voiceInterrupt);
                }}
              >
                Interrupt by voice: {voiceInterrupt ? "On" : "Off"}
              </button>
            )}
            {manual && (
              <div className="controls">
                <button
                  className="compact hold"
                  aria-pressed={voice.held}
                  data-held={voice.held ? "true" : undefined}
                  disabled={mute || paused || !connected}
                  onPointerDown={(e) => {
                    e.currentTarget.setPointerCapture(e.pointerId);
                    hold(true);
                  }}
                  onLostPointerCapture={() => hold(false)}
                  onKeyDown={(e) => {
                    if ([" ", "Enter"].includes(e.key)) {
                      e.preventDefault();
                      if (!e.repeat) hold(true);
                    }
                  }}
                  onKeyUp={(e) => {
                    if ([" ", "Enter"].includes(e.key)) {
                      e.preventDefault();
                      hold(false);
                    }
                  }}
                  onBlur={() => hold(false)}
                >
                  Hold to talk
                </button>
                <button
                  className="compact"
                  aria-pressed={tone}
                  title="Play a short tone during slow lookups while your mic is off"
                  onClick={() => {
                    setTone(!tone);
                    client.current?.setWaitTone(!tone);
                  }}
                >
                  <Bell />
                  Wait tone: {tone ? "On" : "Off"}
                </button>
              </div>
            )}
          </div>
          {recovering && (
            <div className="voice-recovery" role="status">
              {state === "reconnecting"
                ? "Your conversation is still here."
                : "This is taking longer than usual."}
              <button className="link" onClick={typeInstead}>
                End call and type
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
