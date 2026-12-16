import {
  ChevronDown,
  CircleCheck,
  AudioLines,
  RotateCcw,
  PanelRight,
  MicOff,
  MessageSquare,
  Database,
} from "lucide-react";
import { cards, loans, type Session, type Workflow } from "../lib/api";
import { useState } from "react";
import { Badge, Tooltip, Mark, Dialog } from "./ui";
export function SyntheticBanner() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <div className="banner">
        <Database />
        Synthetic data · Dec 14, 2026
        <button
          className="link"
          aria-haspopup="dialog"
          onClick={() => setOpen(true)}
        >
          About this preview
        </button>
      </div>
      {open && (
        <Dialog title="About this preview" onClose={() => setOpen(false)}>
          <h2>About this preview</h2>
          <p>
            Meridian Financial is fictional. Every account, transaction and
            verification code is synthetic. Please use sample details only.
          </p>
          <h3>What happens when you ask</h3>
          <p>
            Meridian checks account records and policy rules before showing a
            calculation. Open Sources to see the evidence.
          </p>
          <p>
            During a live call Gemini receives your microphone audio. OpenRouter
            can receive redacted text. Check audio runs on this device.
          </p>
          <h3>What happens when you confirm</h3>
          <p>
            Confirmation creates a simulated service request. No money moves, no
            bank is contacted and no messages are sent. A fresh visit to the
            public preview starts a separate workspace.
          </p>
          <button className="btn" onClick={() => setOpen(false)}>
            Close preview details
          </button>
        </Dialog>
      )}
    </>
  );
}
type Props = {
  session: Session;
  voice: string;
  reason?: string;
  disabled: boolean;
  drawer: boolean;
  toggle: () => void;
  switchTo: (customer: string, workflow: Workflow) => void;
  reset: () => void;
};
export function TopBar({
  session: s,
  voice,
  reason,
  disabled,
  drawer,
  toggle,
  switchTo,
  reset,
}: Props) {
  const { text } = s.capabilities;
  return (
    <header className="top">
      <div className="logo">
        <Mark />
        <div>
          Meridian <span>Financial</span>
        </div>
      </div>
      <span className="sep" />
      <label className="person compact flex">
        <span className="avatar" aria-hidden="true">
          {s.customer.name
            .split(" ")
            .map((part) => part[0])
            .join("")}
        </span>
        {s.customer.name}
        <ChevronDown />
        <select
          aria-label="Customer"
          value={s.customer_id}
          disabled={disabled}
          onChange={(e) => switchTo(e.target.value, loans)}
        >
          {s.profiles.map((person) => (
            <option key={person.id} value={person.id}>
              {person.name}
            </option>
          ))}
        </select>
      </label>
      <div className="tabs" role="group" aria-label="Workflow">
        {([loans, cards] as const).map((w) => (
          <button
            key={w}
            disabled={
              disabled ||
              (w === cards &&
                !s.profiles.find((p) => p.id === s.customer_id)?.has_card)
            }
            aria-pressed={s.workflow_id === w}
            className={s.workflow_id === w ? "on" : ""}
            onClick={() => switchTo(s.customer_id, w)}
          >
            {w === loans ? "Loans" : "Cards"}
          </button>
        ))}
      </div>
      <div className="statuschips">
        <Tooltip
          text={
            text === "Guided"
              ? "OpenRouter is not configured. Use guided questions or supported phrases."
              : text === "Live"
                ? "OpenRouter is configured."
                : "OpenRouter is unavailable. Guided questions still work."
          }
        >
          <Badge
            tone={text === "Live" ? "ok" : text === "Guided" ? "blue" : "amber"}
          >
            {text === "Live" ? <CircleCheck /> : <MessageSquare />}Text: {text}
          </Badge>
        </Tooltip>
        <Tooltip
          text={
            reason ||
            (voice === "Live"
              ? "Gemini Live is configured."
              : "Gemini Live is not configured.")
          }
        >
          <Badge
            tone={
              voice === "Live" ? "ok" : voice === "Reconnecting" ? "amber" : ""
            }
          >
            {voice === "Unavailable" ? <MicOff /> : <AudioLines />}Voice:{" "}
            {voice}
          </Badge>
        </Tooltip>
      </div>
      {s.operator && (
        <>
          <span className="sep" />
          <button className="plain compact" disabled={disabled} onClick={reset}>
            <RotateCcw />
            Reset demo
          </button>
          <button
            className="secondary compact"
            aria-expanded={drawer}
            id="engineering"
            onClick={toggle}
          >
            <PanelRight />
            Engineering
          </button>
        </>
      )}
    </header>
  );
}
