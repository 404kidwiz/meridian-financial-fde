import { useRef, useState } from "react";
import {
  Calculator,
  ChartNoAxesCombined,
  BadgeCheck,
  CircleCheck,
  TriangleAlert,
  CalendarCheck,
  Landmark,
  CreditCard,
  History,
  Pencil,
  Clock,
  ArrowRight,
  X,
} from "lucide-react";
import type { Evidence, Column } from "../state/types";
import { date, label, mask, money, strategy } from "../lib/format";
import { Badge, Card, Chip, Sources } from "./ui";

type Props = {
  card: Evidence;
  send: (message: string) => void;
  account: string;
  readOnly?: boolean;
};
export function References({ card: c }: { card: Evidence }) {
  const sources = c.sources ?? [];
  if (!sources.length && !c.assumptions?.length) return null;
  const summary = sources
    .map((v) => v.split(" · ").slice(0, 2).join(" · "))
    .filter((v) => !v.startsWith("Prior and current"));

  return (
    <Sources items={summary} assumptions={c.assumptions}>
      {sources.map((s, i) => (
        <p key={i}>{s}</p>
      ))}
      {c.rows?.map((r, i) => (
        <p key={i}>
          {r.label} · {r.value}
        </p>
      ))}
      {c.kind === "payment_change" && !c.missing_fields?.length && (
        <p>
          {money(c.previous_payment_cents)} + {money(c.rate_change_cents)} +{" "}
          {money(c.fee_cents)} = {money(c.total_due_cents)}
        </p>
      )}
    </Sources>
  );
}
export function ResultCard({ card: c }: { card: Evidence }) {
  return (
    <Card>
      <div className="row">
        <h3 className="title">
          <Landmark />
          {c.title || "Account details"}
        </h3>
      </div>
      <dl className="facts vertical">
        {c.rows?.map((r, i) => (
          <div key={i} className="row">
            <dt>{r.label}</dt>
            <dd>
              {/^\d{4}-\d{2}-\d{2}$/.test(r.value) ? date(r.value) : r.value}
            </dd>
          </div>
        ))}
      </dl>
      <References card={c} />
    </Card>
  );
}
function Missing({ card: c, send, readOnly }: Props) {
  return (
    <div className="stack history">
      <div role="status" className="inline-note amber">
        <TriangleAlert />
        {c.reason || "Some information could not be verified."}
      </div>
      <Card>
        <div className="row">
          <h3 className="title">
            <History />
            {c.title}
          </h3>
          <Badge tone="amber">
            <TriangleAlert />
            Partial answer
          </Badge>
        </div>
        {c.kind === "payment_change" && (
          <dl className="facts vertical">
            {[
              ["Scheduled payment", c.scheduled_payment_cents],
              ["Rate reset", c.rate_change_cents],
              ["ACH fee", c.fee_cents],
              ["Amount due", c.total_due_cents],
            ].map(
              ([k, v]) =>
                typeof v === "number" && (
                  <div key={k} className="row">
                    <dt>{k}</dt>
                    <dd>{money(v)}</dd>
                  </div>
                ),
            )}
          </dl>
        )}
        {c.merchant && (
          <p>
            {c.merchant} · {money(c.amount_cents)} · {date(c.date)}
          </p>
        )}
        {c.payments?.map((p) => (
          <p key={p.payment_id}>
            {date(p.date)} · {money(p.amount_cents)} ·{" "}
            {p.recovered_on
              ? "Recovered " + date(p.recovered_on)
              : "Unresolved"}
          </p>
        ))}
        <table>
          <caption>Unavailable information</caption>
          <thead>
            <tr>
              <th>Information</th>
              <th>Verification</th>
            </tr>
          </thead>
          <tbody>
            {c.missing_fields?.map((v) => (
              <tr key={v}>
                <th scope="row">{label(v.replace("_cents", ""))}</th>
                <td>Not verified</td>
              </tr>
            ))}
          </tbody>
        </table>
        <References card={c} />
      </Card>
      {!readOnly && (
        <div className="actions">
          <button className="btn" onClick={() => send("")}>
            Retry
          </button>
          <Chip onClick={() => send("Escalate to an agent")}>
            Ask for an agent
          </Chip>
        </div>
      )}
    </div>
  );
}
export function EvidenceCard(props: Props) {
  const { card: c, account, send, readOnly } = props;
  if (c.missing_fields?.length) return <Missing {...props} />;
  switch (c.kind) {
    case "payment_change":
      return (
        <Card>
          <div className="row">
            <h3 className="title">
              <ChartNoAxesCombined />
              Payment change
            </h3>
            <Badge tone="blue">+{money(c.change_cents)} total</Badge>
          </div>
          <div className="ledger">
            <div className="row">
              <span>November payment</span>
              <h2>{money(c.previous_payment_cents)}</h2>
            </div>
            <div className="row change">
              <span>
                Rate reset · {c.previous_apr}% to {c.apr}%
              </span>
              <b>+{money(c.rate_change_cents)}</b>
            </div>
            <div className="row">
              <span>December payment</span>
              <h2>{money(c.scheduled_payment_cents)}</h2>
            </div>
            <div className="row change">
              <span>ACH return fee</span>
              <b>+{money(c.fee_cents)}</b>
            </div>
            <div className="row total">
              <span>December due</span>
              <span className="amount">{money(c.total_due_cents)}</span>
            </div>
          </div>
          <References card={c} />
        </Card>
      );
    case "scenario_comparison":
      return <ScenarioComparison {...props} />;
    case "transaction_review":
      return (
        <Card>
          <div className="row">
            <h3 className="title">
              <CreditCard />
              {c.merchant}
            </h3>
            <Badge tone={c.status === "posted" ? "ok" : "amber"}>
              {c.status === "posted" ? <CircleCheck /> : <Clock />}
              {label(c.status)}
            </Badge>
          </div>
          <div className="summary">
            <div>
              <small>Charge</small>
              <h3>{money(c.amount_cents)}</h3>
            </div>
            <div>
              <small>Transaction date</small>
              <h3>{date(c.date)}</h3>
            </div>
            <div>
              <small>Apex Rewards Visa</small>
              <h3>{mask(account)}</h3>
            </div>
          </div>
          <References card={c} />
          {!readOnly && c.eligible && (
            <button className="btn" onClick={() => send("Dispute this charge")}>
              Dispute this charge
            </button>
          )}
        </Card>
      );
    case "eligibility":
      return (
        <div className="stack mainresult">
          <Card>
            <div className="row">
              <h3 className="title">
                <CalendarCheck />
                Early payoff eligibility
              </h3>
              <span className="meta">Personal loan {mask(account)}</span>
            </div>
            <div>
              <div className="block">
                <div className="row">
                  <h3>Today</h3>
                  <Badge tone={c.eligible ? "ok" : "red"}>
                    {c.eligible ? <CircleCheck /> : <TriangleAlert />}
                    {c.eligible ? "Eligible" : "Restricted"}
                  </Badge>
                </div>
                <p>{c.today}</p>
              </div>
              {c.after && (
                <div className="block">
                  <div className="row">
                    <h3>
                      {c.eligible
                        ? "Payoff terms"
                        : "After " + c.required_payments + " payments"}
                    </h3>
                    {c.fee_percent && (
                      <Badge tone={Number(c.fee_percent) ? "amber" : "ok"}>
                        {c.fee_percent}% fee
                      </Badge>
                    )}
                  </div>
                  <p>{c.after}</p>
                </div>
              )}
            </div>
            <References card={c} />
          </Card>
          {!readOnly && (
            <div className="actions">
              <Chip onClick={() => send("What are my options?")}>
                What are my options?
              </Chip>
              <Chip onClick={() => send("Escalate to an agent")}>
                Ask for an agent
              </Chip>
            </div>
          )}
        </div>
      );
    case "failed_payments":
      return (
        <Card>
          <div className="row">
            <h3 className="title">
              <History />
              Payment history
            </h3>
            <Badge>Last six months</Badge>
          </div>
          {!c.payments.length ? (
            <p>No failed payments in this period.</p>
          ) : (
            <>
              <table>
                <caption>Failed payments and recovery</caption>
                <thead>
                  <tr>
                    <th>Return</th>
                    <th>Reason</th>
                    <th>Recovered</th>
                    <th>Fee</th>
                  </tr>
                </thead>
                <tbody>
                  {c.payments?.map((p) => (
                    <tr key={p.payment_id}>
                      <th scope="row">
                        {date(p.date, true)}
                        <br />
                        {money(p.amount_cents)}
                      </th>
                      <td>
                        {p.reason === "ACH_NETWORK_TIMEOUT"
                          ? "Network timeout"
                          : p.reason === "ACH_R01_INSUFFICIENT_FUNDS"
                            ? "Insufficient funds"
                            : p.reason}
                      </td>
                      <td>
                        {p.recovered_on
                          ? date(p.recovered_on, true)
                          : "Unresolved"}
                      </td>
                      <td>{money(p.fee_cents)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="inline-note blue">
                <BadgeCheck />
                Fee waiver ·{" "}
                {c.waiver_eligible == null
                  ? "Not verified"
                  : c.waiver_eligible
                    ? "Eligible"
                    : "Not eligible"}
              </div>
            </>
          )}
          <References card={c} />
          {!readOnly && (
            <div className="actions">
              <Chip onClick={() => send("Check my last payment")}>
                Check my last payment
              </Chip>
            </div>
          )}
        </Card>
      );
    default:
      return <ResultCard card={c} />;
  }
}
const rows: [keyof Column, string, boolean][] = [
  ["regular_payment_cents", "Regular payment", true],
  ["payments_left", "Payments left", false],
  ["last_payment_cents", "Last payment", true],
  ["future_interest_cents", "Future interest", true],
  ["interest_saved_cents", "Interest saved", true],
  ["months_saved", "Months saved", false],
];
export function requestText(amount: number, choice: string) {
  return (
    "Request a " +
    money(amount) +
    " prepayment to " +
    strategy(choice).toLowerCase()
  );
}
export function ScenarioComparison({ card: c, send, readOnly }: Props) {
  const [edit, set] = useState(false);
  const editButton = useRef<HTMLButtonElement>(null);
  const cancelEdit = () => {
    set(false);
    requestAnimationFrame(() => editButton.current?.focus());
  };
  const amount = money(c.amount_cents);
  const choices = ["reduce_term", "reduce_payment"] as const;
  return (
    <Card className="scenario">
      <div className="row">
        <h3 className="title">
          <Calculator />
          Prepay
          {edit && !readOnly ? (
            <form
              className="flex"
              onSubmit={(e) => {
                e.preventDefault();
                const input = new FormData(e.currentTarget).get("amount");
                set(false);
                send("What if $" + input + " instead?");
              }}
            >
              <input
                className="money"
                name="amount"
                type="number"
                step=".01"
                required
                min=".01"
                max="999999.99"
                defaultValue={c.amount_cents / 100}
                aria-label="Prepayment amount in USD"
                autoFocus
                onKeyDown={(e) => {
                  if (e.key === "Escape") cancelEdit();
                }}
              />
              <button aria-label="Compare amount" className="link">
                <ArrowRight />
              </button>
              <button
                type="button"
                aria-label="Cancel amount edit"
                className="link"
                onClick={cancelEdit}
              >
                <X />
              </button>
            </form>
          ) : (
            <button
              type="button"
              disabled={readOnly}
              ref={editButton}
              aria-label={
                readOnly ? amount : "Edit prepayment amount " + amount
              }
              className="money blue compact"
              onClick={() => set(true)}
            >
              {amount}
              {!readOnly && <Pencil />}
            </button>
          )}
        </h3>
        <Badge tone="amber">
          <Clock />
          Projection
        </Badge>
      </div>
      <table>
        <caption>{amount} prepayment comparison</caption>
        <thead>
          <tr>
            <th scope="col">Scenario</th>
            <th scope="col">Baseline</th>
            <th scope="col">Reduce term</th>
            <th scope="col">Reduce payment</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([key, title, usd], i) => (
            <tr key={key} className={i === 4 ? "savings" : ""}>
              <th scope="row">{title}</th>
              {[c.baseline, c.reduce_term, c.reduce_payment].map((col, n) => (
                <td key={n}>
                  {i >= 4 && !n
                    ? "—"
                    : usd
                      ? money(col?.[key])
                      : (col?.[key] ?? "Not verified")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        {!readOnly && (
          <tfoot>
            <tr>
              <td colSpan={2}>
                {c.amount_cents !== 200000 && (
                  <button
                    className="link follow"
                    onClick={() => send("What if $2,000 instead?")}
                  >
                    What if $2,000 instead?
                    <ArrowRight />
                  </button>
                )}
              </td>
              {choices.map((choice) => (
                <td key={choice}>
                  <button
                    className="link"
                    aria-label={"Request " + amount + " · " + strategy(choice)}
                    onClick={() => send(requestText(c.amount_cents, choice))}
                  >
                    Request
                  </button>
                </td>
              ))}
            </tr>
          </tfoot>
        )}
      </table>

      <References card={c} />
    </Card>
  );
}
export function Superseded({
  old,
  current,
}: {
  old: Evidence;
  current: Evidence;
}) {
  return (
    <Card>
      <div className="row">
        <h3 className="title">{money(old.amount_cents)} prepayment</h3>
        <Badge>Superseded by {money(current.amount_cents)} scenario</Badge>
      </div>
      <small>
        Interest saved · {money(old.reduce_term?.interest_saved_cents)} with a
        shorter term or {money(old.reduce_payment?.interest_saved_cents)} with a
        lower payment
      </small>
      <References card={old} />
    </Card>
  );
}
