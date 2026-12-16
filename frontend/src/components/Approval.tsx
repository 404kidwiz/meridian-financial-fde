import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import {
  CircleCheck,
  Clipboard,
  FileCheck,
  Info,
  Lock,
  Mail,
  X,
} from "lucide-react";
import type { Action } from "../state/types";
import { api, ApiError, type Session } from "../lib/api";
import { mask, money, strategy } from "../lib/format";
import { Badge, Card, Chip, Dialog, Sources } from "./ui";
import { requestText } from "./EvidenceCard";

type Response = Action & {
  challenge_id?: string;
  demo_code?: string;
  attempts_remaining?: number;
};
const title = {
  request_prepayment: "Prepayment",
  request_dispute: "Dispute",
  escalate_to_agent: "Agent follow-up",
};
const actionUrl = (id: string) => "/api/actions/" + encodeURIComponent(id);
function fields(a: Action) {
  const rows: string[][] = [];
  if (a.amount_cents != null)
    rows.push([
      a.strategy ? "Principal payment" : "Amount",
      money(a.amount_cents),
    ]);
  rows.push([
    a.strategy
      ? "Personal loan"
      : a.transaction_id
        ? "Apex Rewards Visa"
        : "Account",
    mask(a.account_suffix),
  ]);
  if (a.strategy) rows.push(["Strategy", strategy(a.strategy)]);
  if (a.merchant) rows.push(["Merchant", a.merchant]);
  if (a.transaction_id) rows.push(["Transaction", a.transaction_id]);
  if (a.summary) rows.push(["Summary", a.summary]);
  return rows;
}
function Summary({ action: a }: { action: Action }) {
  return (
    <div className="summary">
      {fields(a).map(([k, v]) => (
        <div key={k}>
          <small>{k}</small>
          <h3>{v}</h3>
        </div>
      ))}
    </div>
  );
}
function Policy({ action: a }: { action: Action }) {
  return (
    <Sources
      items={[a.policy_id, "v" + a.policy_version].filter(Boolean) as string[]}
    >
      <p>
        {title[a.operation]} terms for {mask(a.account_suffix)} · Proposal
        revision {a.revision}
      </p>
    </Sources>
  );
}
function ConfirmDialog({ action: a }: { action: Action }) {
  return (
    <>
      <div>
        <h3>Confirm {title[a.operation].toLowerCase()} request</h3>
        <p className="small muted">
          Review the details before{" "}
          {a.requires_otp ? "verification" : "submission"}.
        </p>
      </div>
      <dl className="facts vertical">
        {fields(a).map(([k, v]) => (
          <div className="row" key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      <Policy action={a} />
      {a.strategy && (
        <small>
          Your principal will change only after the payment settles.
        </small>
      )}
    </>
  );
}
function OtpDialog({
  code,
  disabled,
  errorId,
  digits,
  setDigits,
}: {
  code: string;
  disabled: boolean;
  errorId?: string;
  digits: string[];
  setDigits: (d: string[]) => void;
}) {
  const instructions = useId();
  const refs = useRef<(HTMLInputElement | null)[]>([]);
  const focus = (i: number) =>
    refs.current[Math.max(0, Math.min(5, i))]?.focus();
  useEffect(() => {
    focus(0);
  }, []);
  const enter = (i: number, text: string) => {
    const values = text.replace(/\D/g, "").slice(0, 6);
    const start = values.length === 6 ? 0 : i;
    const next = [...digits];
    if (!text) next[i] = "";
    for (let j = 0; j < values.length && start + j < 6; j++)
      next[start + j] = values[j];
    setDigits(next);
    focus(start + values.length);
  };
  return (
    <>
      <div>
        <h3>Enter your six-digit code</h3>
        <p className="small muted" id={instructions}>
          Type the code below. Do not say it aloud.
        </p>
      </div>
      <div className="inbox blue">
        <b className="flex small">
          <Mail />
          Demo inbox (simulated SMS)
        </b>
        <code>{code}</code>
      </div>
      <div className="digits">
        {digits.map((value, i) => (
          <input
            key={i}
            ref={(el) => {
              refs.current[i] = el;
            }}
            value={value}
            disabled={disabled}
            type="text"
            inputMode="numeric"
            autoComplete="off"
            maxLength={1}
            aria-label={"Digit " + (i + 1)}
            aria-describedby={
              i === 0 ? [errorId, instructions].filter(Boolean).join(" ") : undefined
            }
            aria-invalid={errorId ? true : undefined}
            onFocus={(e) => e.target.select()}
            onPaste={(e) => {
              e.preventDefault();
              enter(i, e.clipboardData.getData("text"));
            }}
            onChange={(e) => enter(i, e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Backspace" && !value && i) {
                e.preventDefault();
                enter(i - 1, "");
              }
              if (e.key === "ArrowLeft") focus(i - 1);
              if (e.key === "ArrowRight") focus(i + 1);
            }}
          />
        ))}
      </div>
    </>
  );
}
type Props = {
  action: Action;
  session: Session;
  review: boolean;
  open: (v: boolean) => void;
  save: (a: Action) => void;
  send: (m: string) => void;
  busy: (v: boolean) => void;
  expireSession: () => void;
};
const blank = () => Array<string>(6).fill("");
function useResultFocus(id: string) {
  const heading = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => {
    // Recover focus lost to a removed dialog or a selected history entry.
    // Never interrupt someone typing while a status refresh completes.
    const active = document.activeElement;
    if (active === document.body || active?.closest(".account"))
      heading.current?.focus();
  }, [id]);
  return heading;
}
export function ActionProposalCard({
  action: a,
  session,
  review,
  open,
  save,
  send,
  busy,
  expireSession,
}: Props) {
  const [challenge, setChallenge] = useState<{ id: string; code: string }>();
  const [digits, setDigits] = useState(blank);
  const [incorrect, setIncorrect] = useState(false);
  const errorId = useId();
  const resultHeading = useResultFocus(a.state);
  const [message, setMessage] = useState("");
  const [working, setWorking] = useState(false);
  const [checking, setChecking] = useState(false);
  const errorText = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => {
    // A pending request disables the submitter. The OTP inputs handle
    // their own focus when the challenge is present.
    if (message && !working && !challenge) errorText.current?.focus();
  }, [message, working, challenge]);
  const live = useRef(true);
  useEffect(
    () => () => {
      live.current = false;
    },
    [],
  );
  const [remaining, setRemaining] = useState(0);
  useEffect(() => {
    if (!a.retry_after_seconds || a.reason !== "locked") return;
    const until = Date.now() + a.retry_after_seconds * 1000;
    setRemaining(a.retry_after_seconds);
    const timer = window.setInterval(() => {
      const seconds = Math.max(0, Math.ceil((until - Date.now()) / 1000));
      setRemaining(seconds);
      if (!seconds) window.clearInterval(timer);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [a.retry_after_seconds, a.reason]);
  const otp = a.state === "awaiting_otp";
  const close = () => {
    open(false);
    setDigits(blank());
    setIncorrect(false);
    setMessage("");
  };
  const decide = async (approved: boolean, checkOnly = false) => {
    if (working) return;
    setWorking(true);
    busy(true);
    setMessage("");
    setIncorrect(false);
    const path = actionUrl(a.action_id);
    const common = {
      session_id: session.session_id,
      expected_revision: a.revision,
    };
    const confirm = () =>
      api<Response>(path + "/confirm", session.token, { ...common, approved });
    try {
      let response: Response | undefined;
      if (!checkOnly)
        try {
          response =
            approved && otp && challenge
              ? await api<Response>(path + "/verify", session.token, {
                  ...common,
                  challenge_id: challenge.id,
                  otp_code: digits.join(""),
                })
              : await confirm();
        } catch (error) {
          if (
            error instanceof ApiError &&
            error.status !== 504 &&
            error.status < 500
          ) {
            if (error.data.reason === "wrong_code") {
              setDigits(blank());
              setIncorrect(true);
              setMessage(
                "Incorrect code. Attempts remaining · " +
                  error.data.attempts_remaining,
              );
              return;
            }
            if (error.data.state) response = error.data as Response;
            else throw error;
          }
          if (error instanceof ApiError && error.status === 503) throw error;
        }
      // A lost response may have committed the write. Only read its existing ID.
      for (
        let i = 0;
        live.current &&
        (!response || ["confirmed", "submitting"].includes(response.state)) &&
        i < 8;
        i++
      ) {
        setChecking(true);
        await new Promise((resolve) =>
          setTimeout(resolve, Math.min(250 * (i + 1), 1250)),
        );
        try {
          response = await api<Response>(path, session.token);
        } catch (error) {
          if (error instanceof ApiError && error.status === 401) throw error;
          if (error instanceof ApiError && error.data.state)
            response = error.data as Response;
        }
      }
      if (!live.current) return;
      if (!response || ["confirmed", "submitting"].includes(response.state)) {
        save({ ...a, state: "checking_status" });
        close();
        return;
      }
      if (
        response.state === "awaiting_otp" &&
        !response.challenge_id &&
        !challenge &&
        approved
      )
        response = await confirm();
      const { demo_code, challenge_id, ...safe } = response;
      save({ ...a, ...safe });
      if (safe.state === "awaiting_otp") {
        if (challenge_id && demo_code)
          setChallenge({ id: challenge_id, code: demo_code });
        setDigits(blank());
        if (!approved)
          setMessage("Cancellation was not verified. Please try again.");
      } else if (safe.state === "proposed")
        setMessage("No change was recorded. Please review again.");
      else {
        setChallenge(undefined);
        close();
      }
    } catch (e) {
      if (!live.current) return;
      if (e instanceof ApiError && e.status === 401) return expireSession();
      setMessage(
        e instanceof ApiError
          ? e.message
          : "Unable to verify request status. Please try again.",
      );
    } finally {
      if (live.current) {
        busy(false);
        setWorking(false);
        setChecking(false);
      }
    }
  };
  // Reopening by typed or spoken confirmation can remount this card after
  // viewing a receipt. Recover the same challenge once per open, without an OTP.
  useEffect(() => {
    if (review && otp && !challenge && !working) void decide(true);
  }, [review, otp, challenge]);
  const restart = () =>
    send(
      a.strategy
        ? requestText(a.amount_cents!, a.strategy)
        : a.transaction_id
          ? "Dispute " + a.transaction_id
          : "Escalate to an agent",
    );
  const inactive = {
    expired: "This review expired",
    failed: "We couldn’t submit this request",
    declined: "You declined this request",
    superseded: "The previous request is no longer active",
    checking_status: "Checking request status…",
  };
  if (a.state in inactive)
    return (
      <Card>
        <h3 tabIndex={-1} ref={resultHeading}>
          {a.reason === "locked"
            ? "Verification paused"
            : inactive[a.state as keyof typeof inactive]}
        </h3>
        {a.reason && (
          <p>
            {a.reason === "locked"
              ? remaining > 0
                ? "Three incorrect codes. Start again in " +
                  Math.floor(remaining / 60) +
                  "m " +
                  (remaining % 60) +
                  "s. No request was submitted."
                : "You can now start again and request a new code."
              : a.reason.replaceAll("_", " ")}
          </p>
        )}
        {["expired", "failed"].includes(a.state) && (
          <Chip disabled={remaining > 0} onClick={restart}>
            {a.state === "expired" ? "Start again" : "Try again"}
          </Chip>
        )}
        {a.state === "checking_status" && (
          <Chip disabled={working} onClick={() => void decide(true, true)}>
            Check request status
          </Chip>
        )}
        {message && (
          <p ref={errorText} tabIndex={-1} role="alert">
            {message}
          </p>
        )}
      </Card>
    );
  return (
    <Card className="proposal">
      <div className="row">
        <h3 className="title">
          <FileCheck />
          {title[a.operation]} request
        </h3>
        <Badge tone="blue">
          {otp ? (
            <>
              <Lock />
              Verification required
            </>
          ) : (
            "Ready for your review"
          )}
        </Badge>
      </div>
      <Summary action={a} />
      <div className="row">
        <small>
          {a.requires_otp
            ? "After confirming, enter the code from your demo inbox."
            : "Confirmation only"}
        </small>
        <button className="btn" disabled={working} onClick={() => open(true)}>
          {otp ? "Continue verification" : "Review and confirm"}
        </button>
      </div>
      {review && (
        <Dialog
          title={otp ? "Verify request" : "Confirm request"}
          onClose={() => {
            if (!working) close();
          }}
        >
          <div className="row">
            <div className="label">
              {otp
                ? "Step 2 of 2 · Verification"
                : a.requires_otp
                  ? "Step 1 of 2 · Review"
                  : "Review request"}
            </div>
            <button
              className="compact muted"
              disabled={working}
              aria-label="Close review"
              onClick={close}
            >
              <X />
            </button>
          </div>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              if (!otp || digits.join("").length === 6) void decide(true);
            }}
          >
            {otp ? (
              challenge ? (
                <OtpDialog
                  key={message}
                  disabled={working}
                  code={challenge.code}
                  errorId={
                    incorrect && !digits.some(Boolean) ? errorId : undefined
                  }
                  digits={digits}
                  setDigits={setDigits}
                />
              ) : message ? (
                <button
                  type="button"
                  className="link"
                  disabled={working}
                  onClick={() => void decide(true)}
                >
                  Retry verification
                </button>
              ) : (
                <p role="status">Retrieving your verification challenge…</p>
              )
            ) : (
              <ConfirmDialog action={a} />
            )}
            {message && (
              <p
                id={errorId}
                ref={errorText}
                tabIndex={-1}
                role={incorrect ? undefined : "alert"}
                className="bad"
              >
                {message}
              </p>
            )}
            <div className="actions">
              <button
                className="secondary"
                type="button"
                title="Decline this request"
                disabled={working}
                onClick={() => void decide(false)}
              >
                Cancel
              </button>
              <button
                className="btn"
                disabled={working || (otp && digits.join("").length !== 6)}
              >
                {checking
                  ? "Checking request status…"
                  : working
                    ? "Submitting…"
                    : otp
                      ? "Verify and submit"
                      : "Confirm request"}
              </button>
            </div>
          </form>
        </Dialog>
      )}
    </Card>
  );
}
export function ReceiptCard({
  action: a,
  refresh,
  onBack,
  backLabel = "Back to conversation",
}: {
  action: Action;
  refresh: () => void;
  onBack?: () => void;
  backLabel?: string;
}) {
  const [copy, set] = useState("");
  const resultHeading = useResultFocus(a.action_id);
  const ticket = a.receipt?.ticket_id ?? a.ticket_id;
  const time = a.receipt?.requested_at;
  return (
    <div className="stack mainresult">
      <Card className="receipt">
        <div className="row">
          <h3 className="title" tabIndex={-1} ref={resultHeading}>
            <CircleCheck />
            {title[a.operation]} request received
          </h3>
          <Badge tone="ok">
            <CircleCheck />
            Requested
          </Badge>
        </div>
        <div className="row">
          <div className="flex">
            <code className="ticket">{ticket}</code>
            <button
              className="compact ink"
              aria-label="Copy ticket ID"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(ticket!);
                  set("Copied");
                } catch {
                  set("Select the ticket to copy it.");
                }
              }}
            >
              <Clipboard />
            </button>
            <small role="status">{copy}</small>
          </div>
          {time && (
            <small>
              {new Date(time).toLocaleString("en-US", {
                month: "short",
                day: "numeric",
                year: "numeric",
                hour: "numeric",
                minute: "2-digit",
                timeZoneName: "short",
              })}
            </small>
          )}
        </div>
        {a.replayed && <small>Already requested, original receipt</small>}
        <Summary action={a} />
        <div className="inline-note blue">
          <Info />
          {a.strategy
            ? "Principal updates after settlement."
            : a.transaction_id
              ? "Your dispute is awaiting review."
              : "An agent follow-up has been requested."}
        </div>
        <Policy action={a} />
      </Card>
      <div className="actions">
        <Chip onClick={refresh}>Check request status</Chip>
        {onBack && <Chip onClick={onBack}>{backLabel}</Chip>}
      </div>
    </div>
  );
}
