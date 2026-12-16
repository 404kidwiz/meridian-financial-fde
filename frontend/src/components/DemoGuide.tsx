import { useLayoutEffect, useRef } from "react";
import { ArrowRight, CircleCheck, X } from "lucide-react";
import { money } from "../lib/format";
import { pending } from "../state/session";
import type { Turn, Action } from "../state/types";
import { requestText } from "./EvidenceCard";

type Props = {
  turn: Turn;
  action?: Action;
  operator: boolean;
  send: (message: string) => void;
  end: () => void;
};

// Follow the current server result even when a reviewer uses the mic or
// the regular card controls. The guide never approves or submits an action.
function cue(turn: Turn, action: Action | undefined, operator: boolean) {
  if (!turn.final)
    return { label: "Demo guide", text: "Checking your account…" };
  if (action?.operation === "request_prepayment") {
    if (action.state === "requested" && action.ticket_id)
      return {
        label: "Guide complete",
        text: "Your ticket is in Service requests. No money moved.",
        done: true,
      };
    if (action.reason === "locked")
      return {
        label: "Guide paused",
        text: "See the verification instructions below. No request was submitted.",
      };
    if (pending(action))
      return {
        label: "Step 3 of 3",
        text: action.requires_otp
          ? "Review the request below. Enter the demo code on screen only."
          : "Review the request below and confirm if the terms look right.",
      };
  }
  const scenario = turn.cards.find((c) => c.kind === "scenario_comparison");
  const activeAction =
    action &&
    !["declined", "superseded", "expired", "failed"].includes(action.state);
  if (
    turn.stopped ||
    turn.error ||
    activeAction ||
    !scenario?.reduce_term ||
    turn.cards.some((c) => c.missing_fields?.length)
  )
    return {
      label: "Guide paused",
      text: operator
        ? "Continue with the controls below or reset the demo to start over."
        : "Continue with the controls below or reload the page to start over.",
    };
  if (scenario.amount_cents !== 200000)
    return {
      label: "Step 1 of 3",
      text: "Check the payment breakdown below, then compare a $2,000 prepayment.",
      next: "Compare $2,000",
      message: "What if $2,000 instead?",
    };
  return {
    label: "Step 2 of 3",
    text:
      "Reducing the term saves " +
      money(scenario.reduce_term.interest_saved_cents) +
      " in interest. Prepare a request for review.",
    next: "Prepare request",
    message: requestText(scenario.amount_cents, "reduce_term"),
  };
}

export function DemoGuide({ turn, action, operator, send, end }: Props) {
  const panel = useRef<HTMLElement>(null);
  const step = cue(turn, action, operator);
  const message = step.message;
  useLayoutEffect(() => {
    panel.current?.focus({ preventScroll: true });
  }, []);
  return (
    <section
      ref={panel}
      tabIndex={-1}
      className="demo-guide"
      aria-label="Loan walkthrough"
    >
      <div role="status" className="guide-copy">
        <strong className={step.done ? "good" : "ink"}>
          {step.done && <CircleCheck />} {step.label}.{"\u00a0"}
        </strong>
        <span>{step.text}</span>
      </div>
      <div className="guide-controls">
        {message && (
          <button
            className="btn compact"
            onClick={() => {
              panel.current?.focus({ preventScroll: true });
              send(message);
            }}
          >
            {step.next} <ArrowRight />
          </button>
        )}
        <button className="link" onClick={end}>
          {step.done ? "Done" : "Exit guide"} <X />
        </button>
      </div>
    </section>
  );
}
