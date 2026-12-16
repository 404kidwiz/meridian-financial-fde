import {
  useEffect,
  useLayoutEffect,
  useReducer,
  useRef,
  useState,
} from "react";
import { ShieldCheck } from "lucide-react";
import {
  api,
  ApiError,
  type Session,
  type Workflow,
  cards,
  loans,
  marcus,
  streamTurn,
} from "./lib/api";
import { initial, pending, reducer } from "./state/session";
import type { Action, Evidence, Snapshot } from "./state/types";
import { AccountRail } from "./components/AccountRail";
import { ActionProposalCard, ReceiptCard } from "./components/Approval";
import {
  comparisonQuestion,
  ConversationPane,
  JourneyChips,
} from "./components/ConversationPane";
import { DemoGuide } from "./components/DemoGuide";
import { EngineeringDrawer } from "./components/EngineeringDrawer";
import { EvidenceCard, Superseded } from "./components/EvidenceCard";
import { TopBar, SyntheticBanner } from "./components/TopBar";
import { useVoice, VoiceBar } from "./components/VoiceBar";
import { Chip, Dialog, Skeleton } from "./components/ui";

type Switch = {
  customer: string;
  workflow: Workflow;
  reset?: boolean;
  message?: string;
};
const defaultView: Switch = { customer: marcus, workflow: loans };
function App() {
  const [state, dispatch] = useReducer(reducer, initial);
  const { session: s, turns, history, action, review } = state;
  const [drawer, toggle] = useState(false);
  const [compact, setCompact] = useState(window.innerWidth < 1280);
  const [busy, setBusy] = useState(false);
  const [retiring, setRetiring] = useState(false);
  const [loadingAccount, setLoadingAccount] = useState(false);
  const [error, setError] = useState("");
  const [expired, setExpired] = useState(false);
  const [accountError, setAccountError] = useState("");
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [confirm, setConfirm] = useState<Switch>();
  const [retryTarget, setRetryTarget] =
    useState<Pick<Switch, "customer" | "workflow">>();
  const [selected, setSelected] = useState<Action>();
  const [notice, setNotice] = useState("");
  const [guided, setGuided] = useState(false);

  const active = useRef("");
  const accountVersion = useRef(0);
  const switching = useRef(false);
  const snapshotTasks = useRef(new Set<Promise<void>>());
  const request = useRef<AbortController | null>(null);
  const voice = useVoice(s, dispatch, expireSession);
  function expireSession() {
    active.current = "";
    request.current?.abort();
    voice.end();
    setRetryTarget(undefined);
    setExpired(true);
    setError("The demo session ended. Start a new session to continue.");
  }
  const latest = turns.at(-1);
  const load = (session: Session) => {
    const version = ++accountVersion.current;
    setAccountError("");
    setLoadingAccount(true);
    let task!: Promise<void>;
    task = (async () => {
      try {
        const result = await api<Snapshot>(
          "/api/account/snapshot?workflow_id=" + session.workflow_id,
          session.token,
        );
        if (
          active.current === session.session_id &&
          version === accountVersion.current
        )
          setSnapshot(result);
      } catch (e) {
        if (
          active.current !== session.session_id ||
          version !== accountVersion.current
        )
          return;
        if (e instanceof ApiError && e.status === 401) expireSession();
        else setAccountError("We couldn’t load your account.");
      } finally {
        snapshotTasks.current.delete(task);
        if (snapshotTasks.current.size === 0) setLoadingAccount(false);
      }
    })();
    snapshotTasks.current.add(task);
    return task;
  };
  const ask = async (message: string, session = s) => {
    if (!session || !message.trim() || session.session_id !== active.current)
      return;
    setNotice("");
    setSelected(undefined);
    request.current?.abort();
    const controller = (request.current = new AbortController());
    const clientId = crypto.randomUUID();
    dispatch({ type: "send", id: clientId, message });
    voice.client.current?.textStarted();
    let id: string = clientId,
      generation: number | undefined,
      done = false;
    try {
      await streamTurn(session, message, controller.signal, (event) => {
        id = event.turn_id ?? id;
        generation = event.generation ?? generation;
        if (event.type === "done" || (event.type === "error" && event.turn_id))
          done = true;
        dispatch({
          type: "event",
          event,
          sessionId: session.session_id,
          clientId,
        });
      });
      if (!done && !controller.signal.aborted)
        dispatch({
          type: "network",
          id,
          message: "The lookup ended before we could verify the result.",
        });
    } catch (e) {
      if (
        !controller.signal.aborted &&
        e instanceof ApiError &&
        e.status === 401
      )
        expireSession();
      if (!controller.signal.aborted)
        dispatch({
          type: "network",
          id,
          message:
            e instanceof ApiError
              ? e.message
              : "Unable to reach account servicing. Please try again.",
        });
    } finally {
      if (request.current === controller) {
        request.current = null;
        voice.client.current?.textDone(generation);
      }
    }
  };
  const switchSession = async ({
    customer,
    workflow,
    reset,
    message,
  }: Switch) => {
    if (switching.current) return;
    switching.current = true;
    setRetiring(true);
    setBusy(true);
    setGuided(false);
    setError("");
    setRetryTarget(undefined);
    setConfirm(undefined);
    setNotice("");
    request.current?.abort();
    voice.end();
    dispatch({ type: "stop" });
    try {
      // Wait for any in-flight snapshot on the previous session before retiring it.
      if (snapshotTasks.current.size) {
        ++accountVersion.current;
        await Promise.allSettled([...snapshotTasks.current]);
      }
      if (reset && s) await api("/api/demo/reset", s.token, {});
      const session = await api<Session>(
        "/api/auth/session",
        expired ? "" : (s?.token ?? ""),
        { customer_id: customer, workflow_id: workflow, operator: true },
      );
      active.current = session.session_id;
      setRetiring(false);
      setExpired(false);
      setSnapshot(undefined);
      setSelected(undefined);
      toggle(false);
      dispatch({
        type: "session",
        session,
        preserve: !expired && !reset && s?.customer_id === customer,
      });
      await load(session);
      if (message) void ask(message, session);
    } catch (e) {
      if (s && e instanceof ApiError && e.status === 401) {
        expireSession();
        return;
      }
      // Retry only the safe customer/workflow session open — never replay resets or messages.
      setRetryTarget({ customer, workflow });
      setError(
        e instanceof ApiError
          ? e.message
          : "Could not connect to Meridian. Check the local service and retry.",
      );
    } finally {
      switching.current = false;
      setRetiring(false);
      setBusy(false);
    }
  };
  useEffect(() => {
    void switchSession(defaultView);
    const resize = () => setCompact(window.innerWidth < 1280);
    window.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("resize", resize);
      request.current?.abort();
    };
  }, []);
  useLayoutEffect(() => {
    voice.client.current?.setPaused(!!review);
  }, [review, voice.client]);

  useEffect(() => {
    if (action?.state === "requested" && s) void load(s);
  }, [action?.ticket_id]);
  useEffect(() => {
    if (latest?.voice && (latest.cards.length > 0 || latest.final))
      setSelected(undefined);
  }, [latest?.id, latest?.voice, latest?.cards.length, latest?.final]);
  useEffect(() => {
    if (action) setSelected(undefined);
  }, [action]);
  useEffect(() => {
    if (voice.state === "unavailable" && latest?.voice && !latest.final)
      dispatch({ type: "stop" });
  }, [voice.state]);
  // Do not leave a stale call, request review or OTP form actionable after expiry.
  if (!s || expired)
    return (
      <main className="startup">
        <SyntheticBanner />
        <section className="card">
          <h1>Meridian Financial</h1>
          {error ? (
            <>
              <p role="alert" id="session-error">
                {error}
              </p>
              <Chip
                autoFocus
                aria-describedby="session-error"
                disabled={busy}
                onClick={() =>
                  void switchSession(
                    retryTarget ??
                      (s
                        ? { customer: s.customer_id, workflow: s.workflow_id }
                        : defaultView),
                  )
                }
              >
                {s ? "Start a new session" : "Retry"}
              </Chip>
            </>
          ) : (
            <Skeleton />
          )}
        </section>
      </main>
    );
  const sessionId = s.session_id;
  const change = (customer: string, workflow: Workflow, message?: string) => {
    if (busy || switching.current) return;
    if (customer === s.customer_id && workflow === s.workflow_id) {
      if (message) void ask(message);
      return;
    }
    if (voice.active || pending(action))
      setConfirm({ customer, workflow, message });
    else void switchSession({ customer, workflow, message });
  };
  const save = (a: Action) => {
    setSelected(undefined);
    dispatch({ type: "action", sessionId, action: a });
  };
  const showRequest = async (id: string) => {
    if (switching.current) return;
    try {
      const receipt = await api<Action>(
        "/api/actions/" + encodeURIComponent(id),
        s.token,
      );
      if (active.current === sessionId) {
        setSelected(receipt);
        setNotice("Request status refreshed.");
      }
    } catch (e) {
      if (active.current !== sessionId) return;
      if (e instanceof ApiError && e.status === 401) expireSession();
      else
        setNotice(
          "Unable to refresh request status. Select the request to try again.",
        );
    }
  };
  const closeDrawer = () => {
    toggle(false);
    document.getElementById("engineering")?.focus();
  };
  const inspector =
    drawer && s.operator ? (
      <EngineeringDrawer
        token={s.token}
        traceId={[
          latest?.id,
          latest?.trace,
          latest?.stopped ? "stopped" : "",
          latest?.final ? "final" : "",
          action?.ticket_id,
        ].join("-")}
        onClose={closeDrawer}
        onReload={(version) => {
          if (
            action &&
            pending(action) &&
            action.policy_id === "POL-PP-01" &&
            action.policy_version !== version
          )
            save({
              ...action,
              state: "superseded",
              reason: "Policy updated to v" + version + ". Review new terms.",
            });
        }}
      />
    ) : null;
  const latestEvidence = turns.findLast((t) => t.cards.length && !t.stopped);
  const all = turns.flatMap((t) => t.cards);
  // A cardless clarification or refusal retires earlier controls. A pending
  // dispute may still show the matching transaction while awaiting approval.
  const showPrior = !latest?.final || latest.stopped || pending(action);
  const current = [
    ...((showPrior ? latestEvidence : latest)?.cards ?? []),
  ].sort(
    (a, b) =>
      Number(!!a.missing_fields?.length) - Number(!!b.missing_fields?.length),
  );
  const scenario = current.find((c) => c.kind === "scenario_comparison");
  const prior = all.findLast(
    (c) =>
      c.kind === "scenario_comparison" &&
      c !== scenario &&
      c.amount_cents !== scenario?.amount_cents,
  );
  // Fixed-rate loans return an installment summary alongside the projection.
  const payment =
    current.find((c) => c !== scenario) ??
    all.findLast((c) => c.kind === "payment_change");
  const proposal =
    action &&
    action.state !== "requested" &&
    (pending(action) ||
      action.state === "checking_status" ||
      (state.actionTurn === turns.length && action.state !== "superseded"));
  const currentReceipt =
    action?.state === "requested" &&
    (state.actionTurn === turns.length || (latest?.voice && !latest?.customer))
      ? action
      : undefined;
  const receipt = (review ? undefined : selected) ?? currentReceipt;
  const viewingSelected =
    !!selected &&
    (!currentReceipt || selected.action_id !== currentReceipt.action_id);
  const idle = !current.length && !proposal && !receipt;
  const transaction =
    proposal && action?.operation === "request_dispute"
      ? current.find(
          (c) =>
            c.kind === "transaction_review" &&
            c.transaction_id === action.transaction_id,
        )
      : undefined;
  const split =
    !receipt &&
    (proposal
      ? !!transaction
      : (!!scenario && !!(payment || prior)) || current.length > 1);
  const previous = all.filter(
    (c, i) =>
      (!!proposal || !!receipt || !current.includes(c)) &&
      !(
        scenario &&
        !proposal &&
        !receipt &&
        ["scenario_comparison", "payment_change"].includes(c.kind)
      ) &&
      all.findLastIndex((o) => o.kind === c.kind && o.title === c.title) === i,
  );
  const render = (card: Evidence, readOnly = false) => (
    <EvidenceCard
      key={card.kind + card.title}
      account={s.active_account_id}
      card={card}
      send={(m) => void ask(m || latestEvidence?.customer || "")}
      readOnly={
        readOnly ||
        (card.kind === "transaction_review" && latestEvidence !== latest)
      }
    />
  );
  const variant = receipt
    ? "receipt-view"
    : transaction
      ? "dispute-view"
      : idle
        ? "welcome-view"
        : scenario && prior
          ? "followup-view"
          : current.some((c) => c.missing_fields?.length)
            ? "partial-view"
            : current[0]?.kind === "eligibility"
              ? "eligibility-view"
              : "comparison-view";
  const walkthrough = guided && latest && (
    <DemoGuide
      turn={latest}
      action={action}
      operator={s.operator}
      send={ask}
      end={() => {
        setGuided(false);
        document.getElementById("message-meridian")?.focus();
      }}
    />
  );
  return (
    <div
      className={variant + (turns.length + history.length > 1 ? " dense" : "")}
    >
      <TopBar
        session={s}
        disabled={busy}
        voice={
          voice.state === "unavailable"
            ? "Unavailable"
            : voice.state === "reconnecting"
              ? "Reconnecting"
              : "Live"
        }
        reason={voice.reason}
        drawer={drawer}
        toggle={() => toggle(!drawer)}
        reset={() => setConfirm({ ...defaultView, reset: true })}
        switchTo={change}
      />
      <div className={drawer && !compact ? "withdrawer" : ""}>
        <main className="workspace">
          <SyntheticBanner />
          {turns.length + history.length > 0 && (
            <h1 className="sr">Account servicing</h1>
          )}
          {confirm && (
            <div className="confirmation actions" role="alert">
              {confirm.reset
                ? "Reset demo data and clear this conversation?"
                : confirm.customer === s.customer_id
                  ? "Switching products ends any call and cancels any unconfirmed request."
                  : "Switching customers ends any call, cancels unconfirmed requests and clears this conversation."}
              <Chip onClick={() => setConfirm(undefined)}>Cancel</Chip>
              <button
                className="btn"
                disabled={busy}
                onClick={() => void switchSession(confirm)}
              >
                {confirm.reset
                  ? "Confirm reset"
                  : confirm.customer === s.customer_id
                    ? "Switch product"
                    : "Switch customer"}
              </button>
            </div>
          )}
          {error && (
            <div role="alert" className="inline-note red">
              {error}
              <Chip
                disabled={busy}
                onClick={() => void switchSession(retryTarget ?? defaultView)}
              >
                Retry
              </Chip>
            </div>
          )}
          <div className="canvas" inert={retiring}>
            <section className="stage">
              {walkthrough && !voice.available ? (
                walkthrough
              ) : (
                <VoiceBar
                  key={"call" + sessionId}
                  voice={voice}
                  disabled={busy}
                  startGuide={
                    !busy &&
                    !guided &&
                    !turns.length &&
                    s.customer_id === marcus &&
                    s.workflow_id === loans
                      ? () => {
                          setGuided(true);
                          void ask(comparisonQuestion);
                        }
                      : undefined
                  }
                  onStop={() => {
                    if (latest?.voice) dispatch({ type: "stop" });
                  }}
                />
              )}
              <ConversationPane
                key={sessionId}
                session={s}
                turns={turns}
                history={history}
                receipt={currentReceipt}
                send={ask}
                disabled={!!review || busy}
              />
            </section>
            {voice.available && walkthrough}
            {action?.state === "superseded" &&
              !proposal &&
              state.actionTurn === turns.length && (
                <p className="inline-note amber" role="status">
                  {action.reason ||
                    "The previous request is no longer active. Nothing was submitted."}
                </p>
              )}
            {(notice || state.notice) && (
              <p className="inline-note blue" role="status">
                {notice || state.notice}
              </p>
            )}
            <div className={"evidence " + (split ? "" : "single")}>
              <AccountRail
                key={sessionId}
                snapshot={snapshot}
                error={accountError}
                disabled={busy || loadingAccount}
                reload={() => {
                  if (!busy && !loadingAccount && !switching.current)
                    void load(s);
                }}
                isCard={s.workflow_id === cards}
                showRequest={(id) => void showRequest(id)}
                reviewCharge={(message) => void ask(message)}
              />
              {idle ? (
                <JourneyChips
                  session={s}
                  disabled={busy}
                  onAsk={(w, m) => change(s.customer_id, w, m)}
                />
              ) : receipt ? (
                <ReceiptCard
                  action={receipt}
                  refresh={() => void showRequest(receipt.action_id)}
                  onBack={
                    viewingSelected ? () => setSelected(undefined) : undefined
                  }
                  backLabel={
                    pending(action)
                      ? "Return to pending request"
                      : "Back to conversation"
                  }
                />
              ) : proposal && action ? (
                <>
                  {transaction && render(transaction, true)}
                  <ActionProposalCard
                    key={action.action_id}
                    action={action}
                    session={s}
                    save={save}
                    expireSession={expireSession}
                    review={review === action.action_id}
                    open={(v) =>
                      dispatch({
                        type: "review",
                        id: v ? action.action_id : undefined,
                      })
                    }
                    busy={setBusy}
                    send={ask}
                  />
                </>
              ) : scenario ? (
                <>
                  {prior ? (
                    <div className="stack previous">
                      <Superseded old={prior} current={scenario} />
                      {payment && render(payment)}
                    </div>
                  ) : (
                    payment && render(payment)
                  )}
                  {render(scenario)}
                </>
              ) : (
                current.map((c) => render(c))
              )}
            </div>
            {!idle && !busy && (
              <JourneyChips
                compact
                session={s}
                disabled={busy}
                onAsk={(w, m) => change(s.customer_id, w, m)}
              />
            )}
            {previous.length > 0 && (
              <details className="previous-results">
                <summary>Earlier results</summary>
                {previous.map((c) => render(c, true))}
              </details>
            )}
            <footer className="railfooter">
              <ShieldCheck />
              <span>
                Powered by <b>Blue Machines</b>
              </span>
            </footer>
          </div>
        </main>
        {inspector && compact ? (
          <Dialog
            title="Engineering"
            className="drawer-overlay"
            onClose={closeDrawer}
          >
            {inspector}
          </Dialog>
        ) : (
          inspector
        )}
      </div>
    </div>
  );
}
export default App;
