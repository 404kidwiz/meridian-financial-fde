import { useEffect, useState } from "react";
import { RefreshCw, X } from "lucide-react";
import { api } from "../lib/api";
import { Badge, Skeleton } from "./ui";
import "./engineering.css";

type Span = {
  name: string;
  offset_ms: number;
  duration_ms: number;
  attempt: number;
  status: string;
};
type Trace = {
  trace_id: string;
  provider: string;
  duration_ms: number;
  outcome: string;
  spans: Span[];
  grounding_warning?: boolean;
  metrics: Record<string, number | string | boolean>;
};
type Log = {
  traces: Trace[];
  audit: { ticket_id: string | null; event: string; timestamp: string }[];
};
type Summary = { preset: string; policy: { version: string; clause: string } };
const presets = {
  normal: "Normal",
  slow_payments: "Slow payments (1,500ms)",
  payments_unavailable: "Payments unavailable",
  policy_unavailable: "Policy unavailable",
  lost_receipt: "Lose one receipt response",
};
const tabs = ["Trace", "Failures", "Policy", "Audit"];
type Props = {
  token: string;
  traceId?: string | null;
  onClose: () => void;
  onReload: (version: string) => void;
};
const ms = (n: number) => (n < 1 ? n.toFixed(2) : Math.round(n)) + " ms";

function Waterfall({ traces }: { traces: Trace[] }) {
  const [index, setIndex] = useState(0);
  const trace = traces[index] ?? traces[0];
  if (!trace)
    return (
      <p className="note">Ask a question to see its timing and sources here.</p>
    );
  const spans = [...trace.spans].sort((a, b) => a.offset_ms - b.offset_ms);
  const totalMs = Math.max(trace.duration_ms, 0.01);
  return (
    <>
      {traces.length > 1 && (
        <select
          aria-label="Choose trace"
          value={index}
          onChange={(e) => setIndex(+e.target.value)}
        >
          {traces.map((t, i) => (
            <option key={t.trace_id} value={i}>
              {i === 0 ? "Latest" : "#" + (traces.length - i)} · {t.provider} ·{" "}
              {ms(t.duration_ms)}
            </option>
          ))}
        </select>
      )}
      <div className="block">
        <div className="row">
          <strong>{trace.provider}</strong>
          <code>{ms(trace.duration_ms)}</code>
        </div>
        <code className="muted">{trace.trace_id}</code>
        <div className="chart">
          {spans.map((s, i) => (
            <div
              className="span"
              key={i}
              title={s.name + " at " + ms(s.offset_ms) + " · " + s.status}
            >
              <span>
                {s.name}
                {s.attempt > 1 ? " ×" + s.attempt : ""}
              </span>
              <div className="track">
                <i
                  className={
                    s.status !== "ok"
                      ? "late"
                      : s.attempt > 1
                        ? "retry"
                        : s.name === "calculation"
                          ? "verified"
                          : ""
                  }
                  style={{
                    left: (100 * s.offset_ms) / totalMs + "%",
                    width: (100 * s.duration_ms) / totalMs + "%",
                  }}
                />
              </div>
              <code>{ms(s.duration_ms)}</code>
            </div>
          ))}
        </div>
        <div className="tags">
          <Badge tone={trace.outcome === "completed" ? "ok" : "amber"}>
            {trace.outcome}
          </Badge>
          {spans
            .filter((s) => s.status !== "ok")
            .map((s, i) => (
              <Badge key={i} tone="amber">
                {s.name} · {s.status}
              </Badge>
            ))}
          {trace.grounding_warning && <Badge tone="amber">Check figures</Badge>}
        </div>
        {Object.entries(trace.metrics ?? {}).map(([k, v]) => (
          <div className="row" key={k}>
            <span>{k.replaceAll("_", " ")}</span>
            <code>{String(v)}</code>
          </div>
        ))}
      </div>
      <p className="note">
        Bars share a clock. Overlapping lookups run together. The total is
        elapsed time across the turn.
      </p>
    </>
  );
}

export function EngineeringDrawer({
  token,
  traceId,
  onClose,
  onReload,
}: Props) {
  const [tab, setTab] = useState("Trace"),
    [log, setLog] = useState<Log>(),
    [summary, setSummary] = useState<Summary>(),
    [message, setMessage] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [rev, setRev] = useState(0);
  useEffect(() => {
    let live = true;
    Promise.all([
      api<Log>("/api/telemetry/traces", token),
      api<Summary>("/api/telemetry/summary", token),
    ])
      .then(([l, s]) => {
        if (live) {
          setLog(l);
          setSummary(s);
          setError("");
        }
      })
      .catch(() => {
        if (live) setError("Unable to load engineering data. Try refreshing.");
      });
    return () => {
      live = false;
    };
  }, [token, traceId, rev, tab]);
  async function change(preset?: string) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      if (preset) {
        await api("/api/chaos/config", token, { preset });
        setMessage(
          preset === "normal"
            ? "Normal service restored."
            : "Preset applied to the next lookup.",
        );
      } else {
        const policy = await api<Summary["policy"]>(
          "/api/policies/reload",
          token,
          {},
        );
        setMessage("Loaded version " + policy.version + ".");
        onReload(policy.version);
      }
      setRev((n) => n + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Try again.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <aside className="drawer engineering" aria-label="Engineering">
      <div className="row">
        <h3>Engineering</h3>
        <div className="flex gap-2">
          <button
            aria-label="Refresh engineering data"
            onClick={() => setRev((n) => n + 1)}
          >
            <RefreshCw />
          </button>
          <button aria-label="Close engineering" onClick={onClose}>
            <X />
          </button>
        </div>
      </div>
      <div className="tablist" role="tablist" aria-label="Engineering sections">
        {tabs.map((name, i) => (
          <button
            key={name}
            type="button"
            role="tab"
            id={"engineering-tab-" + i}
            aria-controls={log && summary ? "engineering-panel" : undefined}
            tabIndex={tab === name ? 0 : -1}
            aria-selected={tab === name}
            className={tab === name ? "active" : ""}
            onClick={() => {
              setMessage("");
              setError("");
              setTab(name);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                e.preventDefault();
                const next =
                  tabs[
                    (i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) %
                      tabs.length
                  ];
                setMessage("");
                setError("");
                setTab(next);
                e.currentTarget.parentElement
                  ?.querySelectorAll<HTMLButtonElement>('[role="tab"]')
                  [tabs.indexOf(next)]?.focus();
              }
            }}
          >
            {name}
          </button>
        ))}
      </div>
      {error && (
        <p className="note" role="alert">
          {error}
        </p>
      )}
      {!log || !summary ? (
        !error && <Skeleton />
      ) : (
        <div
          role="tabpanel"
          id="engineering-panel"
          aria-labelledby={"engineering-tab-" + tabs.indexOf(tab)}
          tabIndex={0}
        >
          {tab === "Trace" && (
            <Waterfall traces={log.traces} key={log.traces[0]?.trace_id} />
          )}
          {tab === "Failures" && (
            <div className="stack">
              <h4>Service conditions</h4>
              {Object.entries(presets).map(([k, v]) => (
                <button
                  disabled={busy}
                  className={summary.preset === k ? "btn" : "secondary"}
                  key={k}
                  aria-pressed={summary.preset === k}
                  onClick={() => change(k)}
                >
                  {v}
                </button>
              ))}
              <button
                className="link"
                disabled={busy}
                onClick={() => change("normal")}
              >
                Reset faults
              </button>
            </div>
          )}
          {tab === "Policy" && (
            <div className="stack">
              <h4>Prepayment policy</h4>
              <code>
                POL-PP-01 ·{" "}
                {summary.policy.version.startsWith("v")
                  ? summary.policy.version
                  : "v" + summary.policy.version}
              </code>
              <p>{summary.policy.clause}</p>
              <p className="note">
                Edit the rule and version in policies.yaml, then reload to apply
                it across the demo.
              </p>
              <button
                className="secondary"
                onClick={() => change()}
                disabled={busy}
              >
                Reload policy
              </button>
            </div>
          )}
          {tab === "Audit" &&
            (log.audit.length ? (
              log.audit.map((item, i) => (
                <div className="block" key={i}>
                  <strong>{item.event.replaceAll("_", " ")}</strong>
                  <div className="row">
                    {item.ticket_id && <code>{item.ticket_id}</code>}
                    <time>{new Date(item.timestamp).toLocaleTimeString()}</time>
                  </div>
                </div>
              ))
            ) : (
              <p className="note">No actions recorded for this customer.</p>
            ))}
        </div>
      )}
      {message && (
        <p className="note" role="status">
          {message}
        </p>
      )}
    </aside>
  );
}
