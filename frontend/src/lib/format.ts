const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
export const money = (cents?: number | null) =>
  cents == null ? "Not verified" : usd.format(cents / 100);
export const date = (iso?: string, short = false) =>
  iso
    ? new Date(iso.slice(0, 10) + "T12:00:00").toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: short ? undefined : "numeric",
      })
    : "Not verified";
export const label = (value: string) =>
  value.replaceAll("_", " ").replace(/^./, (s) => s.toUpperCase());
export const mask = (account: string) => "•••" + account.slice(-4);
export const strategy = (s?: string) =>
  s === "reduce_term"
    ? "Reduce term"
    : s === "reduce_payment"
      ? "Reduce payment"
      : "Not specified";
export function checking(dependency?: string) {
  const labels: Record<string, string> = {
    payments: "your payment history",
    loans: "your loan",
    policies: "the policy",
    policy: "the policy",
    cards: "your card",
    servicing: "your requests",
  };
  return "Checking " + (labels[dependency ?? ""] ?? "your account");
}
