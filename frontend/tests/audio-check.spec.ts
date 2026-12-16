import { test, expect, type Page } from "@playwright/test";

// Never touch the physical microphone, even on a machine with saved permissions.
async function openCheck(page: Page, mode: "signal" | "denied" | "late") {
  await page.route("**/api/auth/session", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.capabilities.voice = "Live";
    await route.fulfill({ response, json });
  });
  await page.addInitScript((mode) => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: async () => {
        document.body.dataset.mic = "requested";
        if (mode === "denied")
          throw new DOMException("Denied", "NotAllowedError");
        if (mode === "late")
          await new Promise((resolve) =>
            window.addEventListener("grant", resolve, { once: true }),
          );
        const fake = new AudioContext();
        const destination = fake.createMediaStreamDestination();
        const signal = fake.createOscillator();
        signal.connect(destination);
        signal.start();
        const track = destination.stream.getAudioTracks()[0];
        const stop = track.stop.bind(track);
        track.stop = () => {
          stop();
          document.body.dataset.mic = track.readyState;
          void fake.close();
        };
        return destination.stream;
      },
    });
  }, mode);
  const connections: string[] = [];
  await page.routeWebSocket("**/ws/voice/**", (socket) => {
    connections.push(socket.url());
  });
  await page.goto("/");
  const trigger = page.getByRole("button", { name: "Check audio" });
  await trigger.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Check audio" });
  await expect(dialog).toContainText("Nothing is recorded or sent.");
  await expect(page.locator("body")).not.toHaveAttribute(
    "data-mic",
    "requested",
  );
  return { trigger, dialog, connections };
}

test("local speaker and mic check works without a call, then releases the track on Escape", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1024, height: 720 });
  const { trigger, dialog, connections } = await openCheck(page, "signal");
  await dialog.getByRole("button", { name: "Play test tone" }).click();
  await expect(dialog.getByRole("status")).toContainText("Check your volume");
  await expect(page.locator("body")).not.toHaveAttribute(
    "data-mic",
    "requested",
  );
  await dialog.getByRole("button", { name: "Test mic" }).click();
  await expect(dialog.getByRole("status")).toContainText("Mic input detected");
  await expect
    .poll(() =>
      dialog
        .getByRole("meter")
        .evaluate((el) => (el as HTMLMeterElement).value),
    )
    .toBeGreaterThan(0);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  await expect(page.locator("body")).toHaveAttribute("data-mic", "ended");
  expect(connections).toHaveLength(0);
});

test("late microphone grants are stopped immediately after closing", async ({
  page,
}) => {
  const { dialog, connections } = await openCheck(page, "late");
  await dialog.getByRole("button", { name: "Test mic" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-mic", "requested");
  await dialog.getByRole("button", { name: "Close audio check" }).click();
  await page.evaluate(() => window.dispatchEvent(new Event("grant")));
  await expect(page.locator("body")).toHaveAttribute("data-mic", "ended");
  expect(connections).toHaveLength(0);
});

test("permission denial leaves both tests and guided demo available", async ({
  page,
}) => {
  const { dialog, connections } = await openCheck(page, "denied");
  await dialog.getByRole("button", { name: "Test mic" }).click();
  await expect(dialog.getByRole("status")).toContainText("browser settings");
  await expect(dialog.getByRole("button", { name: "Test mic" })).toBeEnabled();
  await expect(
    dialog.getByRole("button", { name: "Play test tone" }),
  ).toBeEnabled();
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: "Compare loan options" }),
  ).toBeEnabled();
  expect(connections).toHaveLength(0);
});

test("the microphone turns off after eight seconds even if the dialog stays open", async ({
  page,
}) => {
  const { dialog, connections } = await openCheck(page, "signal");
  await dialog.getByRole("button", { name: "Test mic" }).click();
  await expect(dialog.getByRole("status")).toContainText("Mic input detected");
  await expect(page.locator("body")).toHaveAttribute("data-mic", "ended", {
    timeout: 12000,
  });
  await expect(dialog.getByRole("status")).toContainText("The mic is off.");
  await expect(dialog.getByRole("meter")).toHaveJSProperty("value", 0);
  await expect(dialog.getByRole("button", { name: "Test mic" })).toBeEnabled();
  expect(connections).toHaveLength(0);
});

test("a keyless session keeps its single guided entry point", async ({
  page,
}) => {
  await page.route("**/api/auth/session", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.capabilities.voice = "Unavailable";
    await route.fulfill({ response, json });
  });
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "Compare loan options" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Check audio" })).toHaveCount(
    0,
  );
});
