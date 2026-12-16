import { test, expect, type Page } from "@playwright/test";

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
  await expect(page.getByRole("button", { name: "Retry call" })).toBeFocused();
  await page.getByRole("button", { name: "Type instead" }).click();
  await expect(page.getByLabel("Message Meridian")).toBeFocused();
  await expect(
    page.getByRole("button", { name: "Compare loan options" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry call" })).toHaveCount(0);
  await page.getByText("Explain my payment").click();
  await expect(page.locator(".scenario")).toContainText("$908.90");
});

for (const target of ["Elena", "Cards"]) {
  test(`expired voice session restarts in ${target} without reusing stale auth`, async ({
    page,
  }) => {
    await page.addInitScript(() => {
      Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
        value: async () =>
          new AudioContext().createMediaStreamDestination().stream,
      });
    });
    let connections = 0;
    await page.routeWebSocket("**/ws/voice/**", (socket) => {
      connections++;
      socket.onMessage((data) => {
        if (
          typeof data !== "string" ||
          JSON.parse(data).type !== "authenticate"
        )
          return;
        if (connections === 1) void socket.close({ code: 4401 });
        else socket.send(JSON.stringify({ type: "ready" }));
      });
    });
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    const customer = page.getByLabel("Customer", { exact: true });
    const checkTarget = async () => {
      if (target === "Elena")
        await expect(page.getByText("•••1094")).toBeVisible();
      else
        await expect(button("Cards")).toHaveAttribute("aria-pressed", "true");
    };
    await page.goto("/");
    if (target === "Elena")
      await customer.selectOption({ label: "Elena Rostova" });
    else await button("Cards").click();
    await checkTarget();
    await button("Start call").click();
    await expect(page.getByRole("alert")).toContainText("session ended");
    await expect(button("Retry call")).toHaveCount(0);
    const login = page.waitForRequest("**/api/auth/session");
    await button("Start a new session").click();
    expect(Boolean(await (await login).headerValue("authorization"))).toBe(
      false,
    );
    await checkTarget();
    expect(connections).toBe(1);
    await button("Start call").click();
    await expect(page.locator(".call")).toHaveAttribute(
      "data-state",
      "listening",
    );
    await button(target === "Elena" ? "End" : "Loans").click();
    if (target === "Cards") {
      await expect(button("Switch product")).toBeVisible();
      await button("Cancel").click();
      await expect(page.locator(".call")).toHaveAttribute(
        "data-state",
        "listening",
      );
      await button("Loans").click();
      await button("Switch product").click();
      await expect(button("Loans")).toHaveAttribute("aria-pressed", "true");
    }
    await expect(page.locator(".call")).toHaveAttribute("data-state", "idle");
  });
}

test("a silent reply remains readable and the next turn stays in the same call", async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: async () =>
        new AudioContext().createMediaStreamDestination().stream,
    });
  });
  let opened = 0;
  let sendNext!: () => void;
  await page.routeWebSocket("**/ws/voice/**", (socket) => {
    opened++;
    socket.onMessage((data) => {
      if (typeof data !== "string" || JSON.parse(data).type !== "authenticate")
        return;
      const turn = { turn_id: "first", generation: 1 };
      const next = { turn_id: "next", generation: 2 };
      for (const event of [
        { type: "ready" },
        {
          ...turn,
          type: "transcript_final",
          role: "assistant",
          text: "Verified answer",
        },
        { ...turn, type: "turn_complete", text_only: true },
        { type: "status", phase: "reconnecting" },
        { type: "ready" },
      ])
        socket.send(JSON.stringify(event));
      sendNext = () => {
        for (const event of [
          {
            ...next,
            type: "transcript_final",
            role: "assistant",
            text: "Next answer",
          },
          { ...next, type: "turn_complete" },
        ])
          socket.send(JSON.stringify(event));
      };
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(page.getByText("Audio unavailable for this reply")).toHaveCount(
    1,
  );
  await expect(page.getByRole("log")).toContainText("Verified answer");
  const announcement = page.locator('.transcript > [aria-live="polite"]');
  await expect(announcement).toHaveText("Meridian. Verified answer");
  sendNext();
  await expect(announcement).toBeEmpty();
  await expect(page.getByText(/Next answer/)).toBeVisible();
  await expect(page.locator(".call")).toHaveAttribute(
    "data-state",
    "listening",
  );
  expect(opened).toBe(1);
});

for (const code of [1000, 1001]) {
  test(`socket close ${code} keeps the comparison and bounds reconnects`, async ({
    page,
  }) => {
    // The provider probe reports ConnectionClosedOK for both close codes.
    // Exercise each browser path without a real microphone or provider.
    await page.addInitScript(() => {
      Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
        value: async () =>
          new AudioContext().createMediaStreamDestination().stream,
      });
    });
    const disconnects: Array<() => Promise<void>> = [];
    await page.routeWebSocket("**/ws/voice/**", (socket) => {
      socket.onMessage((data) => {
        if (typeof data === "string" && JSON.parse(data).type === "authenticate") {
          disconnects.push(() => socket.close({ code }));
          socket.send(JSON.stringify({ type: "ready" }));
        }
      });
    });
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    const call = page.locator(".call");
    const guide = page.getByRole("region", { name: "Loan walkthrough" });
    await page.goto("/");
    await button("Compare loan options").click();
    await expect(guide).toContainText("Step 1 of 3");
    await button("Start call").click();
    await expect(call).toHaveAttribute("data-state", "listening");
    await disconnects[0]();
    if (code === 1001) {
      await expect.poll(() => disconnects.length).toBe(2);
      await expect(call).toHaveAttribute("data-state", "listening");
      await disconnects[1]();
    }
    await expect(button("Retry call")).toBeFocused();
    await button("Type instead").click();
    await expect(page.getByLabel("Message Meridian")).toBeFocused();
    await button("Compare $2,000").click();
    await expect(guide).toContainText("$404.40");
    await expect(page.locator(".proposal, .ticket")).toHaveCount(0);
    expect(disconnects).toHaveLength(code === 1001 ? 2 : 1);
  });
}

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
  await page.getByRole("button", { name: "Compare loan options" }).click();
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
  await call.getByRole("button", { name: "Push-to-talk: Off" }).click();
  await expect(
    call.getByRole("button", { name: "Push-to-talk: On" }),
  ).toHaveAttribute("aria-pressed", "true");
  await call.getByRole("button", { name: "End", exact: true }).click();
  await expect(call).toHaveAttribute("data-state", "idle");
  await expect(call.locator('[aria-live="polite"]')).toHaveText("Call ended");
});

async function speakerCall(page: Page) {
  await page.addInitScript(() => {
    const createAnalyser = AudioContext.prototype.createAnalyser;
    AudioContext.prototype.createAnalyser = function () {
      const meter = createAnalyser.call(this);
      Reflect.set(window, "playbackMeter", meter);
      return meter;
    };
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: async () => {
        const stream = new AudioContext().createMediaStreamDestination().stream;
        const [track] = stream.getAudioTracks();
        Object.defineProperty(window, "captureEnabled", {
          get: () => track.enabled,
        });
        return stream;
      },
    });
  });
  let emit!: (event: Record<string, unknown> | Buffer) => void;
  await page.routeWebSocket("**/ws/voice/**", (socket) => {
    emit = (event) =>
      socket.send(
        Buffer.isBuffer(event)
          ? event
          : JSON.stringify({ generation: 1, turn_id: "demo", ...event }),
      );
    socket.onMessage((data) => {
      if (typeof data === "string" && JSON.parse(data).type === "authenticate")
        socket.send(JSON.stringify({ type: "ready" }));
    });
  });
  await page.goto("/");
  const call = page.locator(".call");
  const enabled = () =>
    page.evaluate(() => Reflect.get(window, "captureEnabled"));
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(call).toHaveAttribute("data-state", "greeting");
  await expect(
    call.getByRole("group", { name: "Call controls" }),
  ).toBeFocused();
  await expect(call).toContainText("Hi, I’m Meridian. How can I help?");
  expect(await enabled()).toBe(false);
  await call.getByRole("button", { name: "Skip" }).click();
  await expect(call).toHaveAttribute("data-state", "listening");
  await expect(
    call.getByRole("group", { name: "Call controls" }),
  ).toBeFocused();
  await expect(call.locator('[aria-live="polite"]')).toHaveText(
    "Meridian is listening.",
  );
  expect(await enabled()).toBe(true);
  return { call, enabled, emit };
}

test("speaker mode keeps capture closed across the greeting, playback gaps and echo tail", async ({
  page,
}) => {
  const { call, enabled, emit } = await speakerCall(page);
  emit({ type: "audio_start" });
  emit(Buffer.alloc(4800, 1));
  await expect(call).toHaveAttribute("data-state", "speaking");
  const composer = page.getByLabel("Message Meridian");
  await composer.focus();
  // A 100 ms buffer and 300 ms tail have both elapsed, but more PCM is coming.
  await page.waitForTimeout(500);
  expect(await enabled()).toBe(false);
  emit(Buffer.alloc(24000, 1));
  emit({ type: "turn_complete" });
  expect(await enabled()).toBe(false);
  await expect(call).toHaveAttribute("data-state", "listening");
  expect(await enabled()).toBe(true);
  await expect(composer).toBeFocused();
  await call.getByRole("button", { name: "End", exact: true }).click();
  await expect(call.getByRole("button", { name: "Start call" })).toBeFocused();
});

test("delayed reply renders continuously and Stop keeps the speaker tail out of capture", async ({
  page,
}) => {
  // Only this test's measurement worklet uses a blob URL. Allow that probe
  // on the intercepted test document without changing the deployed policy.
  await page.route("**/", async (route) => {
    const response = await route.fetch();
    const headers = response.headers();
    if (headers["content-security-policy"]) {
      expect(headers["content-security-policy"]).toContain(
        "default-src 'self'",
      );
      headers["content-security-policy"] += "; script-src 'self' blob:";
    }
    await route.fulfill({ response, headers });
  });
  const { call, enabled, emit } = await speakerCall(page);
  // Measure the rendered stream, independently of the app's scheduling
  // telemetry. The probe emits silence to the output and retains no audio.
  await page.evaluate(async () => {
    const meter: AnalyserNode = Reflect.get(window, "playbackMeter");
    const context = meter.context;
    const source = `
      class Probe extends AudioWorkletProcessor {
        last = 0
        largestGap = 0
        duration = 0
        process(inputs) {
          const samples = inputs[0]?.[0]
          if (samples?.some(x => Math.abs(x) > 0.01)) {
            if (this.last) this.largestGap = Math.max(this.largestGap, currentFrame - this.last)
            this.last = currentFrame + samples.length
            this.duration += samples.length
            this.port.postMessage({duration: this.duration / sampleRate, gap: this.largestGap / sampleRate})
          }
          return true
        }
      }
      registerProcessor("playback-probe", Probe)`;
    const url = URL.createObjectURL(
      new Blob([source], { type: "text/javascript" }),
    );
    try {
      await context.audioWorklet.addModule(url);
    } finally {
      URL.revokeObjectURL(url);
    }
    const probe = new AudioWorkletNode(context, "playback-probe");
    probe.port.onmessage = ({ data }) => Reflect.set(window, "rendered", data);
    meter.disconnect();
    meter.connect(probe).connect(context.destination);
  });

  // The original gaps were 294, 86 and 435 ms. Reproduce their packet
  // arrival times with a continuous, non-silent 24 kHz test signal.
  const packets = [
    [0, 101],
    [395, 320],
    [801, 361],
    [1597, 320],
    [1650, 240],
  ];
  emit({ type: "audio_start" });
  await Promise.all(
    packets.map(
      ([at, duration]) =>
        new Promise<void>((resolve) =>
          setTimeout(() => {
            emit(Buffer.alloc(48 * duration, 12));
            resolve();
          }, at),
        ),
    ),
  );
  await expect(call).toHaveAttribute("data-state", "speaking");
  emit({ type: "turn_complete" });
  expect(await enabled()).toBe(false);
  await expect(call).toHaveAttribute("data-state", "listening");
  const rendered = await page.evaluate(() => Reflect.get(window, "rendered"));
  expect(rendered.duration).toBeGreaterThan(1.32);
  expect(rendered.duration).toBeLessThan(1.37);
  expect(rendered.gap).toBeLessThan(0.03);

  emit({ type: "audio_start", generation: 2, turn_id: "second" });
  emit(Buffer.alloc(96000, 12));
  await call.getByRole("button", { name: "Stop", exact: true }).click();
  expect(await enabled()).toBe(false);
  await expect(call).toHaveAttribute("data-state", "listening");
  expect(await enabled()).toBe(true);
  await call.getByRole("button", { name: "End", exact: true }).click();
});
