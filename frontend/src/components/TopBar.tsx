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
import {
  cards,
  elena,
  loans,
  marcus,
  type Session,
  type Workflow,
} from "../lib/api";
import { Badge, Tooltip, Mark } from "./ui";
export function SyntheticBanner() {
  return (
    <div className="banner">
      <Database />
      Synthetic demo data · as of Dec 14, 2026
    </div>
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
        <span className="avatar">{s.customer_id === marcus ? "MV" : "ER"}</span>
        {s.customer.name}
        <ChevronDown />
        <select
          aria-label="Customer"
          value={s.customer_id}
          disabled={disabled}
          onChange={(e) => switchTo(e.target.value, loans)}
        >
          <option value={marcus}>Marcus Vance</option>
          <option value={elena}>Elena Rostova</option>
        </select>
      </label>
      <div className="tabs" role="group" aria-label="Workflow">
        {([loans, cards] as const).map((w) => (
          <button
            key={w}
            disabled={disabled || (w === cards && s.customer_id === elena)}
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
