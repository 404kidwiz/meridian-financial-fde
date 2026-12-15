import { type Session, type WireEvent, cards } from "../lib/api";
import { mask } from "../lib/format";
import type { Action, Evidence, Turn } from "./types";

export type Store = {
  session?: Session;
  generation: number;
  turns: Turn[];
  history: Turn[];
  action?: Action;
  actionTurn?: number;
  review?: string;
  notice?: string;
};
export const initial: Store = { generation: 0, turns: [], history: [] };
type Update =
  | { type: "session"; session: Session; preserve: boolean }
  | { type: "send"; id: string; message: string }
  | { type: "action"; action: Action; sessionId: string }
  | { type: "review"; id?: string }
  | { type: "network"; id: string; message: string }
  | { type: "event"; event: WireEvent; sessionId: string; clientId?: string }
  | { type: "stop" };
const newTurn = (id: string, generation: number, voice = false): Turn => ({
  id,
  generation,
  voice,
  customer: "",
  assistant: "",
  cards: [],
});
const stop = (turn: Turn): Turn =>
  turn.final
    ? turn
    : {
        ...turn,
        final: true,
        stopped: true,
        status: undefined,
        cards: [],
        provisional: false,
      };
export const pending = (a?: Action) =>
  a?.state === "proposed" || a?.state === "awaiting_otp";
export function reducer(state: Store, update: Update): Store {
  if ("sessionId" in update && update.sessionId !== state.session?.session_id)
    return state;
  switch (update.type) {
    case "session": {
      const session = update.session;
      const divider = {
        ...newTurn(session.session_id, 0),
        divider: true,
        final: true,
        assistant:
          "Switched to " +
          (session.workflow_id === cards
            ? "Apex Rewards Visa "
            : "Personal loan ") +
          mask(session.active_account_id),
      };
      const prior = [...state.history, ...state.turns.map(stop)];
      const history =
        update.preserve && prior.length > 0 ? [...prior, divider] : [];
      return { ...initial, session, history };
    }
    case "send":
      return {
        ...state,
        notice: undefined,
        turns: [
          ...state.turns.map(stop),
          { ...newTurn(update.id, 0), customer: update.message },
        ],
      };
    case "action":
      return {
        ...state,
        action: update.action,
        actionTurn: state.turns.length,
      };
    case "review":
      return { ...state, review: update.id };
    case "network":
      return {
        ...state,
        turns: state.turns.map((t) =>
          t.id === update.id && !t.final
            ? { ...t, error: update.message, final: true, status: undefined }
            : t,
        ),
      };
    case "stop":
      return { ...state, turns: state.turns.map(stop) };
  }
  const { event: e, clientId } = update;
  if (!e.turn_id || !Number.isInteger(e.generation))
    return e.type === "error" ? { ...state, notice: e.message } : state;
  if (e.generation < state.generation) return state;
  const turns = state.turns.slice();
  let index = turns.findIndex((t) => t.id === e.turn_id || t.id === clientId);
  if (index === -1) {
    if (
      clientId ||
      e.type === "interrupt_flush" ||
      e.generation === state.generation
    )
      return state;
    index = turns.length;
    if (index) turns[index - 1] = stop(turns[index - 1]);
    turns.push(newTurn(e.turn_id, e.generation, true));
  }
  const prior = turns[index];
  if (
    prior.stopped ||
    (prior.final && e.type !== "interrupt_flush") ||
    (clientId && e.seq != null && prior.seq != null && e.seq <= prior.seq)
  )
    return state;
  const turn = {
    ...prior,
    id: e.turn_id,
    generation: e.generation,
    seq: e.seq,
  };
  turns[index] = turn;
  const next = { ...state, generation: e.generation, turns };
  switch (e.type) {
    case "interrupt_flush":
      turns[index] = stop({ ...turn, final: false });
      break;
    case "transcript_partial":
    case "transcript_final":
      turn.provisional = e.type === "transcript_partial";
      if (e.role === "customer") turn.customer = e.text ?? "";
      else {
        turn.assistant = e.text ?? "";
        turn.status = undefined;
      }
      break;
    case "status":
      if (e.phase === "pending" && !turn.assistant && !turn.cards.length)
        turn.status = e.dependency;
      if (e.phase === "complete" && turn.status === e.dependency)
        turn.status = undefined;
      break;
    case "calculation":
      turn.cards = [...turn.cards, e as unknown as Evidence];
      turn.status = undefined;
      break;
    case "delta":
      turn.assistant += e.text ?? "";
      turn.status = undefined;
      break;
    case "pending_action": {
      const action = e as unknown as Action;
      next.action = { ...action, state: action.state ?? "proposed" };
      next.actionTurn = turns.length;
      next.review =
        e.review_action_id === action.action_id ? action.action_id : undefined;
      break;
    }
    case "error":
      turn.error =
        e.message ?? "The service could not answer. Please try again.";
      turn.final = true;
      turn.provisional = false;
      turn.status = undefined;
      break;
    case "turn_complete":
    case "done":
      turn.trace = e.trace_id;
      turn.final = true;
      turn.provisional = false;
      turn.status = undefined;
      turn.warning = !!e.grounding_warning;
      turn.textOnly = turn.voice && e.text_only === true;
      if (
        (e.text_mode === "Degraded" || e.text_mode === "Live") &&
        state.session
      )
        next.session = {
          ...state.session,
          capabilities: { ...state.session.capabilities, text: e.text_mode },
        };
      if (e.pending_action_id === null && pending(next.action) && next.action) {
        next.action = { ...next.action, state: "superseded" };
        next.actionTurn = turns.length;
        next.review = undefined;
      }
      break;
  }
  return next;
}
