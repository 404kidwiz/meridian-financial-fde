export type Payment = {
  date: string;
  amount_cents: number;
  payment_id: string;
  status: string;
  reason?: string;
  recovered_on?: string;
  fee_cents: number;
  method: string;
};
export type Snapshot = {
  account?: {
    account_id: string;
    principal_cents: number;
    apr: string;
    remaining_months: number;
    completed_payments: number;
    scheduled_cents: number;
    due_cents: number;
    rate_type: string;
    last_payment_date: string | null;
    last_payment_cents: number | null;
    name: string;
    transactions: {
      transaction_id: string;
      date: string;
      amount_cents: number;
      merchant: string;
      status: string;
    }[];
    statement_cents: number;
    prior_minimum_cents: number;
    interest_cents: number;
  };
  servicing?: { requests: Action[] };
  payments?: { payments: Payment[] };
};
export type Action = {
  action_id: string;
  operation: "request_prepayment" | "request_dispute" | "escalate_to_agent";
  account_suffix: string;
  revision: number;
  policy_id?: string;
  policy_version?: string;
  amount_cents?: number;
  strategy?: string;
  transaction_id?: string;
  merchant?: string;
  summary?: string;
  requires_otp: boolean;
  state:
    | "proposed"
    | "confirmed"
    | "awaiting_otp"
    | "submitting"
    | "requested"
    | "failed"
    | "declined"
    | "expired"
    | "superseded"
    | "checking_status";
  ticket_id?: string;
  replayed?: boolean;
  retry_after_seconds?: number;
  receipt?: { ticket_id: string; requested_at: string; status: string };
  reason?: string;
  message?: string;
};
export type Column = {
  regular_payment_cents: number;
  payments_left: number;
  last_payment_cents: number;
  future_interest_cents: number;
  interest_saved_cents: number;
  months_saved: number;
};
export type Evidence = {
  kind: string;
  title: string;
  sources: string[];
  assumptions?: string[];
  missing_fields?: string[];
  reason?: string;
  rows?: { label: string; value: string }[];
  amount_cents: number;
  baseline: Column;
  reduce_term: Column;
  reduce_payment: Column;
  previous_payment_cents: number;
  rate_change_cents: number;
  scheduled_payment_cents: number;
  fee_cents: number;
  total_due_cents: number;
  change_cents: number;
  previous_apr: string;
  apr: string;
  today: string;
  after: string;
  eligible: boolean;
  completed_payments: number;
  required_payments: number;
  fee_percent: string;
  payments: Payment[];
  waiver_eligible: boolean | null;
  merchant: string;
  status: string;
  transaction_id: string;
  date: string;
};
export type Turn = {
  id: string;
  generation: number;
  customer: string;
  assistant: string;
  voice: boolean;
  final?: boolean;
  warning?: boolean;
  textOnly?: boolean;
  stopped?: boolean;
  provisional?: boolean;
  error?: string;
  status?: string;
  trace?: string;
  divider?: boolean;
  cards: Evidence[];
  seq?: number;
};
