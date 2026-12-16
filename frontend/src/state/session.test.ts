import { describe, it, expect } from "vitest";
import { reducer, initial } from "./session";
import { loans, type Session, type WireEvent } from "../lib/api";

const session: Session = {
  session_id: "s",
  token: "demo",
  customer_id: "person",
  profiles: [],
  workflow_id: loans,
  customer: { name: "Demo" },
  active_account_id: "loan_1234",
  capabilities: { text: "Guided", voice: "Live" },
  operator: false,
};
const start = reducer(initial, { type: "session", session, preserve: false });
const event = (data: Partial<WireEvent>, sessionId = "s") => ({
  type: "event" as const,
  sessionId,
  event: { type: "transcript_final", turn_id: "t1", generation: 1, ...data },
});
describe("shared session ordering", () => {
  it("labels a verified voice fallback without losing the answer", () => {
    const state = reducer(
      start,
      event({ text: "Verified answer", role: "assistant" }),
    );
    const next = reducer(
      state,
      event({ type: "turn_complete", text_only: true }),
    );
    expect(next.turns[0]).toMatchObject({
      assistant: "Verified answer",
      final: true,
      textOnly: true,
    });
  });
  it("keeps cut-off words but removes abandoned status, evidence and late events", () => {
    let state = reducer(start, event({ text: "Cut off", role: "assistant" }));
    state = reducer(state, event({ type: "calculation" }));
    state = reducer(state, event({ type: "interrupt_flush" }));
    const next = reducer(state, event({ type: "delta", text: "old" }));
    expect(next).toBe(state);
    expect(next.turns[0]).toMatchObject({
      stopped: true,
      assistant: "Cut off",
      cards: [],
    });
  });
  it("drops all lower generations including stale review events", () => {
    const current = reducer(
      start,
      event({ turn_id: "t2", generation: 2, text: "New" }),
    );
    for (const type of [
      "calculation",
      "delta",
      "status",
      "pending_action",
      "interrupt_flush",
      "turn_complete",
    ]) {
      expect(reducer(current, event({ type }))).toBe(current);
    }
  });
  it("retains read-only history for workflows but drops retired sessions", () => {
    const prev = reducer(start, event({ text: "Old" }));
    const current = reducer(prev, {
      type: "session",
      session: { ...session, session_id: "n", workflow_id: "credit_cards" },
      preserve: true,
    });
    expect(current.history[1].divider).toBe(true);
    expect(current.turns).toEqual([]);
    expect(reducer(current, event({ type: "pending_action" }))).toBe(current);
  });
  it("deduplicates SSE sequence numbers and appends deltas to the original customer row", () => {
    const state = reducer(start, {
      type: "send",
      id: "local",
      message: "Why?",
    });
    const delta = {
      ...event({ type: "delta", text: "Answer", seq: 2 }),
      clientId: "local",
    };
    const next = reducer(reducer(state, delta), delta);
    expect(next.turns).toHaveLength(1);
    expect(next.turns[0]).toMatchObject({
      customer: "Why?",
      assistant: "Answer",
    });
  });
  it("finalizes a turn on error so aria-busy clears and network fallback cannot overwrite it", () => {
    const sent = reducer(start, {
      type: "send",
      id: "local",
      message: "Check payments",
    });
    const errored = reducer(sent, {
      ...event({ type: "error", message: "Payments service timed out." }),
      clientId: "local",
    });
    expect(errored.turns[0]).toMatchObject({
      final: true,
      provisional: false,
      error: "Payments service timed out.",
    });
    const afterNetwork = reducer(errored, {
      type: "network",
      id: "t1",
      message: "The lookup ended before we could verify the result.",
    });
    expect(afterNetwork.turns[0].error).toBe("Payments service timed out.");
  });
  it("does not prepend a SessionDivider when switching workflows from an empty Welcome state", () => {
    const switched = reducer(start, {
      type: "session",
      session: { ...session, session_id: "c1", workflow_id: "credit_cards" },
      preserve: true,
    });
    expect(switched.history).toEqual([]);
    expect(switched.turns).toEqual([]);
  });
});
