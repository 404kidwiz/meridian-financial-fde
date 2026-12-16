import {
  ArrowUp,
  Mic,
  Keyboard,
  TriangleAlert,
  CircleStop,
  ArrowUpRight,
  Calculator,
  History,
  CalendarCheck,
  CreditCard,
} from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Action, Turn } from "../state/types";
import { type Session, type Workflow, loans, cards, marcus } from "../lib/api";
import { Mark, Badge, Chip, Card } from "./ui";
import { date, checking } from "../lib/format";

export const comparisonQuestion =
  "Why did my payment increase and what if I pay $5,000 extra?";
const prompts: {
  title: string;
  description: string;
  message: string;
  icon: typeof CreditCard;
  workflow?: Workflow;
}[] = [
  {
    title: "Explain my payment",
    description: "Understand the change in my bill",
    icon: Calculator,
    message: comparisonQuestion,
  },
  {
    title: "Check failed payments",
    description: "Review the last six months",
    icon: History,
    message: "Show failed payments in the last six months",
  },
  {
    title: "Check early payoff",
    description: "See eligibility and possible fees",
    icon: CalendarCheck,
    message: "Am I eligible for early payoff?",
  },
  {
    workflow: cards,
    title: "Dispute a charge",
    description: "Review my Apex Rewards Visa",
    icon: CreditCard,
    message: "Review the $489 Apex Cloud Digital charge",
  },
];
export function JourneyChips({
  session,
  onAsk,
  compact = false,
  disabled = false,
}: {
  session: Session;
  onAsk: (w: Workflow, m: string) => void;
  compact?: boolean;
  disabled?: boolean;
}) {
  const actions =
    session.customer_id === marcus
      ? prompts
      : [
          {
            title: "Check next payment",
            description: "See the scheduled amount and total due",
            icon: CalendarCheck,
            message: "What's my next payment?",
          },
          prompts[1],
          prompts[2],
          {
            title: "Find my last payment",
            description: "Check the most recent settled installment",
            icon: History,
            message: "What was my last payment?",
          },
        ];
  const buttons = actions.map(
    ({ title, description, message, icon: Icon, workflow = loans }) => {
      const ask = () => onAsk(workflow, message);
      return compact ? (
        <Chip key={title} disabled={disabled} onClick={ask}>
          <Icon />
          {title}
        </Chip>
      ) : (
        <button
          key={title}
          className="journey"
          disabled={disabled}
          onClick={ask}
        >
          <Icon />
          <span>
            <b>{title}</b>
            <small>{description}</small>
          </span>
          <ArrowUpRight />
        </button>
      );
    },
  );
  return compact ? (
    <div className="actions quick">{buttons}</div>
  ) : (
    <Card className="guides">
      <h3>Quick actions</h3>
      <div className="chips">{buttons}</div>
    </Card>
  );
}
function StatusLine({ name }: { name?: string }) {
  const [visible, set] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => set(true), 350);
    return () => clearTimeout(timer);
  }, []);
  return visible ? <small role="status">● {checking(name)}</small> : null;
}
function MessageRow({
  turn: t,
  send,
  archived = false,
}: {
  turn: Turn;
  send: (message: string) => void;
  archived?: boolean;
}) {
  if (t.divider)
    return (
      <div className="divider">
        <span className="line" />
        {t.assistant}
        <span className="line" />
      </div>
    );
  return (
    <div className={"turn stack " + (archived ? "archived" : "")}>
      {t.customer && (
        <div
          className={
            "message user " + (t.provisional && !t.assistant ? "draft" : "")
          }
        >
          {t.voice ? <Mic /> : <Keyboard />}
          <span>{t.customer}</span>
          {/\bUSD\b/i.test(t.customer) && <Badge>USD</Badge>}
        </div>
      )}
      {(t.assistant || t.stopped) && (
        <div
          className={
            "message assistant " +
            (t.stopped ? "muted" : t.provisional ? "draft" : "")
          }
        >
          <Mark />
          <p>
            <span className="role">Meridian</span>
            {t.textOnly && <Badge>Audio unavailable for this reply</Badge>}{" "}
            {t.assistant.replace(/\b\d{4}-\d{2}-\d{2}\b/g, (iso) => date(iso))}{" "}
            {t.stopped && (
              <Badge>
                <CircleStop />
                Stopped
              </Badge>
            )}
          </p>
        </div>
      )}
      {!t.voice && !t.final && !t.assistant && !t.cards.length && (
        <StatusLine name={t.status} />
      )}
      {t.warning && (
        <div className="inline-note amber">
          <TriangleAlert />
          Check the card for exact figures.
        </div>
      )}
      {t.error && (
        <div role="alert" className="stack">
          <p className="bad">{t.error}</p>
          {!archived && (
            <div className="actions">
              {t.customer && (
                <Chip onClick={() => send(t.customer)}>Retry</Chip>
              )}
              <Chip onClick={() => send("Escalate to an agent")}>
                Ask for an agent
              </Chip>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
type Props = {
  session: Session;
  turns: Turn[];
  history: Turn[];
  receipt?: Action;
  disabled: boolean;
  send: (v: string) => void;
};
export function ConversationPane({
  session,
  turns,
  history,
  receipt,
  disabled,
  send,
}: Props) {
  const [text, setText] = useState("");
  const log = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const submit = () => {
    if (text.trim() && !disabled) {
      send(text);
      setText("");
      stick.current = true;
    }
  };
  useLayoutEffect(() => {
    if (log.current && stick.current)
      log.current.scrollTop = log.current.scrollHeight;
  }, [turns, history, receipt]);
  useLayoutEffect(() => {
    const el = log.current;
    if (!el) return;
    const observer = new ResizeObserver(() => {
      if (stick.current) el.scrollTop = el.scrollHeight;
    });
    observer.observe(el);
    for (const row of el.children) observer.observe(row);
    return () => observer.disconnect();
  }, [turns.length, history.length]);
  // Keep one live region mounted. Closing a review must not re-announce the
  // old proposal alongside the receipt, or narrate an already spoken answer.
  const latest = turns.at(-1);
  const lastAnnounced = useRef<string | null>(null);
  const [announcement, setAnnouncement] = useState("");
  useEffect(() => {
    if (
      !latest?.final ||
      !latest.assistant ||
      latest.divider ||
      latest.stopped ||
      latest.error ||
      (latest.voice && !latest.textOnly) ||
      disabled ||
      receipt
    ) {
      setAnnouncement("");
    } else if (lastAnnounced.current !== latest.id) {
      lastAnnounced.current = latest.id;
      setAnnouncement("Meridian. " + latest.assistant);
    }
  }, [latest, disabled, receipt]);
  const empty = !turns.length && !history.length;
  return (
    <section className="transcript" aria-label="Conversation">
      <span className="sr" aria-live="polite" aria-atomic="true">
        {announcement}
      </span>
      {empty ? (
        <div className="welcome">
          <h1>How can I help, {session.customer.name.split(" ")[0]}?</h1>
          <p className="muted">
            {session.workflow_id === cards
              ? "Review a charge, check posted interest or ask about your statement."
              : "Ask about your payment, interest rate or payoff options."}
          </p>
        </div>
      ) : (
        <div
          ref={log}
          role="log"
          aria-live="off"
          aria-label="Conversation history"
          tabIndex={0}
          aria-busy={!!turns.length && !turns.at(-1)?.final}
          className="log"
          onScroll={(e) => {
            const el = e.currentTarget;
            stick.current =
              el.scrollHeight - el.scrollTop - el.clientHeight < 36;
          }}
        >
          {history.map((t) => (
            <MessageRow key={t.id} turn={t} send={send} archived />
          ))}
          {turns.map((t) => (
            <MessageRow key={t.id} turn={t} send={send} />
          ))}
          {receipt?.state === "requested" &&
            (receipt.ticket_id || receipt.receipt?.ticket_id) && (
              <div className="inline-note blue" role="status">
                {receipt.operation === "request_prepayment"
                  ? "Ticket created. Your loan balance has not changed."
                  : receipt.operation === "request_dispute"
                    ? "Ticket created. Your dispute is awaiting review."
                    : "Ticket created for agent follow-up."}
              </div>
            )}
        </div>
      )}
      <form
        className="input"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <textarea
          id="message-meridian"
          disabled={disabled}
          rows={1}
          aria-label="Message Meridian"
          placeholder={
            "Ask about your " +
            (session.workflow_id === loans ? "loan" : "card") +
            "…"
          }
          value={text}
          maxLength={2000}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              submit();
            }
          }}
        />
        <button className="btn" disabled={disabled || !text.trim()}>
          <ArrowUp />
          Send
        </button>
      </form>
    </section>
  );
}
