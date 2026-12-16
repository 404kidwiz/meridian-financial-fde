import { expect, test } from "@playwright/test";

test("speaker loopback rejects a delayed greeting and reply but captures the next caller", async ({
  page,
}) => {
  // Render the real welcome clip. Return the speaker bus to the synthetic mic
  // at 50% gain with 180 ms of delay. No hardware or upstream connection.
  await page.route("**/api/auth/session", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.capabilities.voice = "Live";
    await route.fulfill({ response, json });
  });
  await page.addInitScript(() => {
    let context: AudioContext;
    const resume = AudioContext.prototype.resume;
    AudioContext.prototype.resume = function () {
      context = this;
      return resume.call(this);
    };
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: async () => {
        const mic = context.createMediaStreamDestination();
        const delay = context.createDelay();
        delay.delayTime.value = 0.18;
        const gain = context.createGain();
        gain.gain.value = 0.5;
        delay.connect(gain).connect(mic);
        const create = context.createAnalyser.bind(context);
        context.createAnalyser = () => {
          const playback = create();
          playback.connect(delay);
          const samples = new Float32Array(playback.fftSize);
          const stats = { active: 0 };
          Reflect.set(window, "stats", stats);
          const timer = setInterval(() => {
            playback.getFloatTimeDomainData(samples);
            if (samples.some((x) => Math.abs(x) > 0.01)) stats.active++;
            if (context.state === "closed") clearInterval(timer);
          }, 20);
          return playback;
        };
        // Positive control through exactly the same delay line after listening resumes.
        Reflect.set(window, "caller", () => {
          const tone = context.createOscillator();
          tone.connect(delay);
          tone.start();
          tone.stop(context.currentTime + 0.4);
        });
        return mic.stream;
      },
    });
  });
  let nonSilent = 0;
  let reply!: () => void;
  await page.routeWebSocket("**/ws/voice/**", (socket) => {
    socket.onMessage((data) => {
      if (typeof data === "string") {
        if (JSON.parse(data).type === "authenticate")
          socket.send(JSON.stringify({ type: "ready" }));
      } else if (data.some((x) => x !== 0)) nonSilent++;
    });
    reply = () => {
      const turn = { generation: 1, turn_id: "echo" };
      socket.send(JSON.stringify({ ...turn, type: "audio_start" }));
      const tone = Buffer.alloc(48000);
      for (let i = 0; i < 24000; i++)
        tone.writeInt16LE(
          Math.round(12000 * Math.sin((i * Math.PI) / 30)),
          i * 2,
        );
      socket.send(tone);
      socket.send(JSON.stringify({ ...turn, type: "turn_complete" }));
    };
  });
  await page.goto("/");
  const call = page.locator(".call");
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(call).toHaveAttribute("data-state", "greeting");
  await expect(call).toContainText("Hi, I’m Meridian. How can I help?");
  await expect(call).toHaveAttribute("data-state", "listening", {
    timeout: 8000,
  });
  const activity = () =>
    page.evaluate(() => Reflect.get(window, "stats").active as number);
  const greeting = await activity();
  expect(greeting).toBeGreaterThan(30);
  reply();
  await expect(call).toHaveAttribute("data-state", "speaking");
  await expect(call).toHaveAttribute("data-state", "listening");
  expect((await activity()) - greeting).toBeGreaterThan(25);
  await page.waitForTimeout(400);
  expect(nonSilent).toBe(0);
  await page.evaluate(() => Reflect.get(window, "caller")());
  await expect.poll(() => nonSilent).toBeGreaterThan(5);
  await call.getByRole("button", { name: "End", exact: true }).click();
});
