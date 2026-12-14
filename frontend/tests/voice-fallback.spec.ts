import { test, expect } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("**/api/auth/session", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.capabilities.voice = "Live";
    await route.fulfill({ response, json });
  });
});

test("simulated microphone denial leaves guided text usable", async ({
  page,
}) => {
  // Exercise permission handling without accessing a physical mic or a provider.
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: async () => {
        document.body.dataset.micRequested = "true";
        throw new DOMException("Denied", "NotAllowedError");
      },
    });
  });
  await page.goto("/");
  const start = page.getByRole("button", { name: "Start call" });
  await expect(start).toBeVisible();
  await expect(page.locator("body")).not.toHaveAttribute(
    "data-mic-requested",
    "true",
  );
  await start.click();
  await expect(
    page.getByRole("main").getByText(/Microphone access was denied/),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry call" })).toBeVisible();
  await page.getByRole("button", { name: "Type instead" }).click();
  await expect(page.getByLabel("Message Meridian")).toBeFocused();
  await page.getByText("Explain my payment").click();
  await expect(page.locator(".scenario")).toContainText("$908.90");
});

test("a reconnecting call can end into text without losing the guided comparison", async ({
  page,
}) => {
  // A silent Web Audio output and a local Playwright WebSocket take the
  // place of the physical mic and the hosted provider for this test.
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: async () =>
        new AudioContext().createMediaStreamDestination().stream,
    });
  });
  await page.routeWebSocket("**/ws/voice/**", (socket) => {
    socket.onMessage((data) => {
      if (
        typeof data === "string" &&
        JSON.parse(data).type === "authenticate"
      ) {
        socket.send(JSON.stringify({ type: "ready" }));
        socket.send(JSON.stringify({ type: "status", phase: "reconnecting" }));
      }
    });
  });
  await page.setViewportSize({ width: 1024, height: 720 });
  await page.goto("/");
  await page.getByRole("button", { name: "Start guided demo" }).click();
  const guide = page.getByRole("region", { name: "Loan walkthrough" });
  await expect(guide).toContainText("Step 1 of 3");
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(
    page.getByText("Your conversation is still here."),
  ).toBeVisible();
  await page.getByRole("button", { name: "End call and type" }).click();
  await expect(page.getByLabel("Message Meridian")).toBeFocused();
  await expect(page.locator(".call")).toHaveAttribute("data-state", "idle");
  await guide.getByRole("button", { name: "Compare $2,000" }).click();
  await expect(guide).toContainText("$404.40");
  await expect(page.getByText(/Superseded by/)).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});

test("slow voice lookups have one cancellable progress message and a gated wait tone", async ({
  page,
}) => {
  // Use Web Audio silence and intercept the socket. No physical device or provider.
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: async () =>
        new AudioContext().createMediaStreamDestination().stream,
    });
  });
  let emit!: (event: Record<string, unknown>) => void;
  const metrics: unknown[] = [];
  await page.routeWebSocket("**/ws/voice/**", (socket) => {
    emit = (event) =>
      socket.send(JSON.stringify({ generation: 1, turn_id: "demo", ...event }));
    socket.onMessage((data) => {
      if (typeof data !== "string") return;
      const message = JSON.parse(data);
      if (message.type === "authenticate")
        socket.send(JSON.stringify({ type: "ready" }));
      if (message.type === "metrics") metrics.push(message);
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Start call" }).click();
  const call = page.locator(".call");
  await expect(call).toHaveAttribute("data-state", "listening");
  await expect(call.getByRole("button", { name: /Wait tone/ })).toHaveCount(0);
  await call.getByRole("button", { name: "Push-to-talk: Off" }).click();
  const tone = call.getByRole("button", { name: /Wait tone/ });
  await expect(tone).toHaveAttribute("aria-pressed", "false");
  await tone.click();
  await expect(tone).toHaveAttribute("aria-pressed", "true");
  emit({ type: "transcript_final", role: "customer", text: "Show payments." });
  const slow = { type: "status", phase: "pending", dependency: "payments" };
  emit(slow);
  emit(slow);
  const status = page
    .getByRole("status")
    .filter({ hasText: "Checking your payment history" });
  await expect(status).toBeVisible();
  await expect(status).toHaveCount(1);
  // Meridian supports desktop widths down to 1024 px.
  for (const width of [1440, 1024]) {
    await page.setViewportSize({ width, height: 844 });
    await expect(
      call.getByRole("button", { name: "Hold to talk" }),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    if (process.env.CAPTURE === "1")
      await call.screenshot({
        path: `${process.env.CAPTURE_DIR ?? "../docs/screenshots"}/voice-checking-${width}.png`,
      });
  }
  expect(metrics).toEqual([]);
  emit({ type: "interrupt_flush" });
  emit(slow);
  await expect(call).toHaveAttribute("data-state", "listening");
  await expect(status).toHaveCount(0);
  await call.getByRole("button", { name: "Push-to-talk: On" }).click();
  await expect(tone).toHaveCount(0);
  await call.getByRole("button", { name: "End", exact: true }).click();
  await expect(call).toHaveAttribute("data-state", "idle");
});
