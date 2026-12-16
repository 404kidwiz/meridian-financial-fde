export type Workflow = "personal_loans" | "credit_cards";
export type Session = {
  token: string;
  session_id: string;
  customer_id: string;
  workflow_id: Workflow;
  customer: { name: string };
  profiles: { id: string; name: string; has_card: boolean }[];
  operator: boolean;
  capabilities: {
    text: "Guided" | "Live" | "Degraded";
    voice: "Unavailable" | "Live";
  };
  active_account_id: string;
};
export const marcus = "cust_marcus_01";

export const loans = "personal_loans";
export const cards = "credit_cards";

export class ApiError extends Error {
  constructor(
    public status: number,
    public data: Record<string, unknown>,
  ) {
    super(
      typeof data.message === "string"
        ? data.message
        : typeof data.detail === "string"
          ? data.detail
          : "Unable to complete this request. Please try again.",
    );
  }
}
async function request(
  path: string,
  token: string,
  body?: unknown,
  signal?: AbortSignal,
) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: {
      ...(token ? { Authorization: "Bearer " + token } : {}),
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: JSON.stringify(body),
    signal: signal ?? AbortSignal.timeout(15000),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(
      response.status,
      typeof data?.detail === "object" && data.detail ? data.detail : data,
    );
  }
  return response;
}
export async function api<T>(
  path: string,
  token: string,
  body?: unknown,
): Promise<T> {
  return (await request(path, token, body)).json();
}
export type WireEvent = {
  type: string;
  turn_id: string;
  generation: number;
  seq?: number;
  text?: string;
  role?: string;
  phase?: string;
  dependency?: string;
  message?: string;
  trace_id?: string;
  grounding_warning?: boolean;
  text_only?: boolean;
  text_mode?: string;
  review_action_id?: string;
  pending_action_id?: string | null;
};

export async function streamTurn(
  session: Session,
  message: string,
  signal: AbortSignal,
  onEvent: (event: WireEvent) => void,
) {
  const { session_id, workflow_id, token } = session;
  const response = await request(
    "/api/chat/turn",
    token,
    { session_id, workflow_id, message, client_turn_id: crypto.randomUUID() },
    signal,
  );
  if (!response.body)
    throw new Error("The conversation stream is unavailable.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "",
    frame = 0,
    queue: WireEvent[] = [];
  const flush = () => {
    frame = 0;
    if (!signal.aborted) queue.forEach(onEvent);
    queue = [];
  };
  try {
    while (!signal.aborted) {
      const { done, value } = await reader.read();
      const parts = (rest + (value ?? "") + (done ? "\n\n" : "")).split(
        /\r?\n\r?\n/,
      );
      rest = parts.pop()!;
      for (const part of parts) {
        const data = part
          .split(/\r?\n/)
          .filter((l) => l.startsWith("data:"))
          .map((l) => l.slice(5))
          .join("\n");
        if (!data.trim()) continue;
        const event: WireEvent = JSON.parse(data);
        queue.push(event);
        if (!frame) frame = requestAnimationFrame(flush);
      }
      if (done) return;
    }
  } finally {
    cancelAnimationFrame(frame);
    flush();
    reader.releaseLock();
  }
}
