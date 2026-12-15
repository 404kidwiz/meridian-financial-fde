import {
  Landmark,
  CreditCard,
  CircleCheck,
  CircleX,
  RotateCcw,
  Ticket,
} from "lucide-react";
import type { Snapshot } from "../state/types";
import { mask, money, date, label } from "../lib/format";
import { Skeleton, Chip } from "./ui";
export function AccountRail({
  snapshot,
  error,
  reload,
  showRequest,
  isCard,
  disabled = false,
}: {
  snapshot?: Snapshot;
  error?: string;
  reload: () => void;
  showRequest: (id: string) => void;
  isCard: boolean;
  disabled?: boolean;
}) {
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
          <section>
            <div className="kind">
              {isCard ? <CreditCard /> : <Landmark />}
              {isCard ? a.name : "Personal loan"}
              <span className="muted small">{mask(a.account_id)}</span>
            </div>
            <div className="balance">
              <small>
                {isCard ? "Statement balance" : "Outstanding principal"}
              </small>
              <h2 className="amount">
                {money(isCard ? a.statement_cents : a.principal_cents)}
              </h2>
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
            <div className="due">
              <div>
                <h4>{isCard ? "Posted interest" : "December due"}</h4>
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
            <h4>{isCard ? "Recent activity" : "Recent ACH activity"}</h4>
            {isCard ? (
              a.transactions.slice(0, 3).map((t) => (
                <div className="activity" key={t.transaction_id}>
                  <CreditCard />
                  <div>
                    {t.merchant}
                    <small>{date(t.date)}</small>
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
                        {p.fee_cents ? "Returned" : "Retried"}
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
                {!recent.length && (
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
          </section>
          <section>
            <h4>Service requests</h4>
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
