import {
  Landmark,
  CreditCard,
  CircleCheck,
  CircleX,
  RotateCcw,
  Ticket,
  X,
  ArrowUpRight,
} from "lucide-react";
import type { Snapshot } from "../state/types";
import { mask, money, date, label } from "../lib/format";
import { useState } from "react";
import { Skeleton, Chip, Dialog } from "./ui";
export function AccountRail({
  snapshot,
  error,
  reload,
  showRequest,
  reviewCharge,
  isCard,
  disabled = false,
}: {
  snapshot?: Snapshot;
  error?: string;
  reload: () => void;
  showRequest: (id: string) => void;
  reviewCharge: (message: string) => void;
  isCard: boolean;
  disabled?: boolean;
}) {
  const [activityOpen, setActivityOpen] = useState(false);
  const [returnsOnly, setReturnsOnly] = useState(false);
  const a = snapshot?.account;
  const recent = snapshot?.payments?.payments ?? [];
  const latest = [...recent].sort((x, y) => y.date.localeCompare(x.date));
  const settled = latest.find((p) => p.status === "settled");
  const failures = latest.filter((p) => p.status === "failed").slice(0, 2);
  return (
    <aside className="card account" aria-label="Account">
      {error || (snapshot && !a) ? (
        <>
          <p role="alert">{error ?? "Account information is unavailable."}</p>
          <Chip disabled={disabled} onClick={reload}>
            Retry account
          </Chip>
        </>
      ) : !a ? (
        <Skeleton />
      ) : (
        <>
          <section className="account-overview">
            <div className="kind">
              {isCard ? <CreditCard /> : <Landmark />}
              {isCard ? a.name : "Personal loan"}
              <span className="muted small">{mask(a.account_id)}</span>
            </div>
            <div className="balance">
              <small>
                {isCard ? "Statement balance" : "Outstanding principal"}
              </small>
              <strong className="amount">
                {money(isCard ? a.statement_cents : a.principal_cents)}
              </strong>
            </div>
            <dl className="facts">
              <div className="row">
                <dt>{isCard ? "Purchase" : label(a.rate_type)} APR</dt>
                <dd>{a.apr}%</dd>
              </div>
              <div className="row">
                <dt>{isCard ? "Prior minimum paid" : "Payments left"}</dt>
                <dd>
                  {isCard
                    ? money(a.prior_minimum_cents)
                    : a.remaining_months +
                      " of " +
                      (a.remaining_months + a.completed_payments)}
                </dd>
              </div>
            </dl>
            {!isCard && (
              <div className="repayment">
                <progress
                  aria-label="Loan installments completed"
                  value={a.completed_payments}
                  max={a.remaining_months + a.completed_payments}
                />
                <span>
                  {a.completed_payments} of{" "}
                  {a.remaining_months + a.completed_payments} payments completed
                </span>
              </div>
            )}
            <div className="due">
              <div>
                <h3 className="rail-label">
                  {isCard ? "Posted interest" : "December due"}
                </h3>
                <small>
                  {isCard
                    ? "Posted to ledger"
                    : a.due_cents > a.scheduled_cents &&
                        failures.some(
                          (p) =>
                            p.fee_cents === a.due_cents - a.scheduled_cents,
                        )
                      ? "Includes " +
                        money(a.due_cents - a.scheduled_cents) +
                        " fee"
                      : a.due_cents > a.scheduled_cents
                        ? "See payment details"
                        : "Scheduled payment"}
                </small>
              </div>
              <h3>{money(isCard ? a.interest_cents : a.due_cents)}</h3>
            </div>
          </section>
          <section>
            <h3 className="rail-label">
              {isCard ? "Recent activity" : "Recent ACH activity"}
            </h3>
            {isCard ? (
              a.transactions.slice(0, 3).map((t) => (
                <div className="activity" key={t.transaction_id}>
                  <CreditCard />
                  <div>
                    {t.merchant}
                    <small>
                      {date(t.date)} · {label(t.status)}
                    </small>
                  </div>
                  <span>{money(t.amount_cents)}</span>
                </div>
              ))
            ) : (
              <>
                {settled && (
                  <div className="activity">
                    <CircleCheck className="good" />
                    <div>
                      {date(settled.date)}
                      <small>Settled</small>
                    </div>
                    <span>{money(settled.amount_cents)}</span>
                  </div>
                )}
                {failures.map((p) => (
                  <div key={p.payment_id} className="activity">
                    {p.fee_cents ? (
                      <CircleX className="bad" />
                    ) : (
                      <RotateCcw className="warn" />
                    )}
                    <div>
                      {date(p.date)}
                      <small>
                        {!p.recovered_on
                          ? "Unresolved"
                          : p.fee_cents
                            ? "Returned"
                            : "Retried"}
                        {p.recovered_on
                          ? " · paid " + date(p.recovered_on, true)
                          : ""}
                      </small>
                    </div>
                    <span>
                      {p.fee_cents ? money(p.fee_cents) + " fee" : "No fee"}
                    </span>
                  </div>
                ))}
                {snapshot?.payments && !recent.length && (
                  <small>No payments yet.</small>
                )}
                {!snapshot?.payments && (
                  <small>
                    Payment activity unavailable.{" "}
                    <button
                      className="link"
                      disabled={disabled}
                      onClick={reload}
                    >
                      Refresh
                    </button>
                  </small>
                )}
              </>
            )}
            <button
              className="link activity-open"
              aria-haspopup="dialog"
              disabled={disabled}
              onClick={() => {
                setReturnsOnly(false);
                setActivityOpen(true);
              }}
            >
              Activity &amp; requests <ArrowUpRight />
            </button>
            {activityOpen && (
              <Dialog
                title="Activity and requests"
                className="modal account-history"
                onClose={() => setActivityOpen(false)}
              >
                <div className="row">
                  <h2>Activity and requests</h2>
                  <button
                    aria-label="Close account activity"
                    onClick={() => setActivityOpen(false)}
                  >
                    <X />
                  </button>
                </div>
                <p className="muted">
                  {a.name} {mask(a.account_id)} · US dollars
                </p>
                <h3>Requests</h3>
                {!snapshot?.servicing ? (
                  <p>Request history is unavailable.</p>
                ) : !snapshot.servicing.requests.length ? (
                  <p>No requests for this account.</p>
                ) : (
                  snapshot.servicing.requests.map((r) => (
                    <button
                      key={r.action_id}
                      className="history-request"
                      onClick={() => {
                        setActivityOpen(false);
                        showRequest(r.action_id);
                      }}
                    >
                      <span>
                        {r.operation === "request_prepayment"
                          ? "Prepayment"
                          : r.operation === "request_dispute"
                            ? "Card dispute"
                            : "Agent follow-up"}{" "}
                        · Requested<small>{r.ticket_id}</small>
                      </span>
                      <span>
                        View receipt <ArrowUpRight />
                      </span>
                    </button>
                  ))
                )}
                <div className="row">
                  <h3>{isCard ? "Card transactions" : "Payment history"}</h3>
                  {!isCard && latest.length > 0 && (
                    <button
                      className="secondary compact"
                      aria-pressed={returnsOnly}
                      onClick={() => setReturnsOnly(!returnsOnly)}
                    >
                      {returnsOnly ? "Show all payments" : "Failed attempts"}
                    </button>
                  )}
                </div>
                <ul className="history-list">
                  {isCard
                    ? a.transactions.map((t) => (
                        <li key={t.transaction_id}>
                          <span>
                            {t.merchant}
                            <small>
                              {date(t.date)} · {label(t.status)}
                            </small>
                          </span>
                          <span>
                            <b>{money(t.amount_cents)}</b>
                            <button
                              type="button"
                              className="link review-charge"
                              disabled={disabled}
                              aria-label={"Review " + t.merchant + " charge"}
                              onClick={() => {
                                setActivityOpen(false);
                                reviewCharge(
                                  "Review the " +
                                    money(t.amount_cents) +
                                    " " +
                                    t.merchant +
                                    " charge",
                                );
                              }}
                            >
                              Review
                            </button>
                          </span>
                        </li>
                      ))
                    : latest
                        .filter((p) => !returnsOnly || p.status === "failed")
                        .map((p) => (
                          <li key={p.payment_id}>
                            <span>
                              {date(p.date)}
                              <small>
                                {p.method} ·{" "}
                                {p.status === "failed" && !p.recovered_on
                                  ? "Unresolved"
                                  : label(p.status)}
                                {p.recovered_on
                                  ? " · Paid " + date(p.recovered_on, true)
                                  : ""}
                              </small>
                            </span>
                            <span>
                              {money(p.amount_cents)}
                              {p.fee_cents > 0 && (
                                <small>+ {money(p.fee_cents)} fee</small>
                              )}
                            </span>
                          </li>
                        ))}
                </ul>
                {!isCard && !latest.length && (
                  <p>
                    {snapshot?.payments
                      ? "No payments yet."
                      : "Payment history is unavailable."}
                  </p>
                )}
                {!isCard && returnsOnly && !failures.length && (
                  <p>No failed attempts in this history.</p>
                )}
                <button
                  className="secondary"
                  onClick={() => setActivityOpen(false)}
                >
                  Back to account
                </button>
              </Dialog>
            )}
          </section>
          <section>
            <h3 className="rail-label">Service requests</h3>
            {snapshot?.servicing ? (
              snapshot.servicing.requests.length ? (
                snapshot.servicing.requests.map((r) => (
                  <button
                    className="link posted"
                    key={r.action_id}
                    onClick={() => showRequest(r.action_id)}
                  >
                    <Ticket />
                    <code>{r.ticket_id}</code> · Requested
                  </button>
                ))
              ) : (
                <small>No open requests</small>
              )
            ) : (
              <button className="link" disabled={disabled} onClick={reload}>
                Refresh requests
              </button>
            )}
          </section>
        </>
      )}
    </aside>
  );
}
