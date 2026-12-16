import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
const screenshot = async (page: Page, name: string) => {
  await page.evaluate(async () => {
    await document.fonts.ready;
    window.scrollTo(0, 0);
  });
  if (process.env.CAPTURE === "1")
    await page.screenshot({
      path:
        (process.env.CAPTURE_DIR || "../docs/screenshots") +
        "/" +
        name +
        ".png",
    });
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect
    .soft(
      violations
        .filter((v) => ["serious", "critical"].includes(v.impact ?? ""))
        .map((v) => [v.id, v.nodes.map((n) => n.target)]),
    )
    .toEqual([]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
};
async function reset(page: Page) {
  await page.getByRole("button", { name: "Reset demo" }).click();
  await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes("/api/account/snapshot") && r.ok(),
    ),
    page.getByRole("button", { name: "Confirm reset" }).click(),
  ]);
  await expect(page.getByText("No open requests")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Quick actions" }),
  ).toBeVisible();
}
test.beforeEach(async ({ page }) => {
  page.on("pageerror", (e) => {
    throw e;
  });
  await page.goto("/");
  await expect(page.getByText("Recent ACH activity")).toBeVisible();
  await reset(page);
});
test("a first-time reviewer can complete the loan guide without typing a prompt", async ({
  page,
}) => {
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const guide = page.getByRole("region", { name: "Loan walkthrough" });
  const start = button("Compare loan options");
  await expect(start).toBeInViewport();
  await start.press("Enter");
  await expect(guide.getByRole("status")).toContainText("Step 1 of 3. Check", {
    timeout: 15000,
  });
  await expect(guide).toBeFocused();
  await expect(page.locator(".scenario")).toContainText("$908.90");
  await screenshot(page, "guide-comparison");
  await page.keyboard.press("Tab");
  await expect(button("Compare $2,000")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(guide).toContainText("Step 2 of 3");
  await expect(guide).toContainText("$404.40");
  await expect(page.getByText(/Superseded by/)).toBeVisible();
  await button("Prepare request").press("Enter");
  await expect(guide).toContainText("Step 3 of 3");
  await expect(page.locator(".proposal")).toContainText("$2,000.00");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.locator(".ticket")).toHaveCount(0);
  await expect(page.getByRole("log")).not.toContainText("Ticket created");
  const log = page.getByRole("log");
  await expect(log).toHaveAttribute("aria-live", "off");
  const announcement = page.locator('.transcript > [aria-live="polite"]');
  await expect(announcement).toContainText("Nothing has been submitted.");
  await page.setViewportSize({ width: 1024, height: 720 });
  await expect(button("Review and confirm")).toBeInViewport({ ratio: 1 });
  await button("Review and confirm").press("Enter");
  await button("Confirm request").press("Enter");
  const code = await page.locator(".inbox code").innerText();
  await page.getByLabel("Digit 1").pressSequentially(code);
  await button("Verify and submit").press("Enter");
  await expect(guide.getByRole("status")).toContainText(
    "Guide complete. Your ticket",
  );
  await expect(announcement).toBeEmpty();
  await expect(log.getByRole("status")).toContainText("Ticket created.");
  await expect(page.getByRole("log")).toContainText(
    "Ticket created. Your loan balance has not changed.",
  );
  await expect(page.locator(".account .posted")).toHaveCount(1);
  await expect(page.locator(".account .amount")).toHaveText("$18,023.23");
  await button("Done").press("Enter");
  await expect(guide).toHaveCount(0);
  await expect(page.getByLabel("Message Meridian")).toBeFocused();
  const ticket = await page.locator(".account .posted code").innerText();
  const accountHeading = page
    .getByRole("complementary", { name: "Account" })
    .getByRole("heading", { level: 2 });
  await expect(accountHeading).toContainText("Personal loan");
  await button("Cards").click();
  await expect(
    page.getByText("Recent activity", { exact: true }),
  ).toBeVisible();
  await expect(accountHeading).toContainText("Apex Rewards Visa");
  await button("Loans").click();
  await expect(page.getByText("Recent ACH activity")).toBeVisible();
  await button("Activity & requests").click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: /Prepayment/ })
    .click();
  await expect(page.locator(".receipt")).toContainText(ticket);
  await expect(page.locator(".receipt")).toContainText("$2,000.00");
  await expect(
    page.getByRole("heading", { name: "Prepayment request received" }),
  ).toBeFocused();
});

test("mobile account history explains the preview and filters recovered payments", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 640 });
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");
  await click("About this preview");
  await expect(dialog).toContainText("No money moves");
  await click("Close preview details");
  await click("Activity & requests");
  const entries = dialog.getByRole("listitem");
  const total = await entries.count();
  expect(total).toBeGreaterThan(2);
  await click("Failed attempts");
  await expect(entries).toHaveCount(2);
  await expect(entries.filter({ hasText: /Paid / })).toHaveCount(2);
  await screenshot(page, "failed-payments");
  await click("Show all payments");
  await expect(entries).toHaveCount(total);
  await click("Back to account");
  await click("Cards");
  await expect(
    page.getByText("Recent activity", { exact: true }),
  ).toBeVisible();
  await click("Activity & requests");
  await expect(dialog).toContainText("Apex Cloud Digital");
  await expect(dialog).toContainText("No requests for this account");
  await click("Close account activity");
  await expect(dialog).toHaveCount(0);
});

test("the guide is optional and never follows a customer switch", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1024, height: 720 });
  const start = page.getByRole("button", { name: "Compare loan options" });
  await start.click();
  await page.getByRole("button", { name: "Exit guide" }).click();
  await expect(page.locator(".scenario")).toContainText("$908.90");
  await expect(
    page.getByRole("region", { name: "Loan walkthrough" }),
  ).toHaveCount(0);
  await reset(page);
  await start.click();
  await expect(page.getByText("Step 1 of 3")).toBeVisible();
  await page
    .getByLabel("Customer", { exact: true })
    .selectOption({ label: "Elena Rostova" });
  await expect(page.getByText("•••1094")).toBeVisible();
  await expect(start).toHaveCount(0);
  await expect(
    page.getByRole("region", { name: "Loan walkthrough" }),
  ).toHaveCount(0);
});
test("guided comparison, changed amount, keyboard review, OTP and verified ticket", async ({
  page,
}) => {
  await screenshot(page, "01-welcome");
  await page.getByText("Explain my payment").click();
  await expect(page.locator(".scenario")).toContainText("$908.90");
  await screenshot(page, "02-comparison");
  const sources = page.getByRole("button", { name: "Sources" }).first();
  await sources.click();
  await expect(
    page.getByText("$789.19 + $6.20 + $35.00 = $830.39"),
  ).toBeVisible();
  await sources.click();
  await page.getByText("What if $2,000 instead?").click();
  await expect(page.getByText(/Superseded by/)).toBeVisible();
  await screenshot(page, "03-follow-up");
  await expect(
    page.getByRole("button", { name: /Request \$5,000/ }),
  ).toHaveCount(0);
  await page
    .getByRole("button", { name: /Request .*Reduce term/ })
    .press("Enter");
  await expect(page.locator(".proposal")).toContainText("$2,000.00");
  await page.getByText("Review and confirm").press("Enter");
  await expect(page.getByRole("dialog")).toContainText("Reduce term");
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Sources" }).press("Enter");
  await expect(dialog.getByText(/Proposal revision/)).toBeVisible();
  await expect(page.locator(".inbox")).toHaveCount(0);
  await page.getByRole("button", { name: "Confirm request" }).press("Enter");
  await expect(page.locator(".inbox")).toBeVisible();
  const firstDigit = page.getByLabel("Digit 1");
  await expect(firstDigit).toBeFocused();
  await expect(firstDigit).toHaveAccessibleDescription(/Do not say it aloud/);
  await screenshot(page, "04-verification");
  await page.keyboard.press("Escape");
  await expect(page.getByText("Continue verification")).toBeFocused();
  await page.getByText("Continue verification").press("Enter");
  const code = await page.locator(".inbox code").innerText();
  await page
    .getByLabel("Digit 1")
    .pressSequentially(code === "000000" ? "111111" : "000000");
  await page.getByText("Verify and submit").press("Enter");
  await expect(page.getByText(/Incorrect code\. Attempts/)).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(firstDigit).toBeFocused();
  await expect(firstDigit).toHaveAttribute("aria-invalid", "true");
  await expect(firstDigit).toHaveAccessibleDescription(
    /Incorrect code.*Do not say it aloud/,
  );
  await page.getByLabel("Digit 1").pressSequentially(code);
  await expect(firstDigit).not.toHaveAttribute("aria-invalid", "true");
  await page.getByText("Verify and submit").press("Enter");
  await expect(page.locator(".ticket")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Prepayment request received" }),
  ).toBeFocused();
  await expect(page.locator(".account .posted")).toHaveCount(1);
  await expect(page.locator(".account .posted")).toContainText(
    await page.locator(".ticket").innerText(),
  );
  await expect(page.locator(".account .amount")).toHaveText("$18,023.23");
  await screenshot(page, "05-receipt");
  await page.getByText("Check request status").click();
  await expect(page.getByText("Request status refreshed.")).toBeVisible();
});
test("interrupt, verify partial results, recover and change customers", async ({
  page,
}) => {
  await page.getByRole("button", { name: "Engineering", exact: true }).click();
  await page.getByText("Failures", { exact: true }).click();
  const slow = page.getByRole("button", { name: /Slow payments/ });
  await slow.click();
  await expect(slow).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Close engineering" }).click();
  await page.getByText("Check failed payments").click();
  await expect(
    page.getByRole("status").filter({ hasText: /Checking/ }),
  ).toBeVisible();
  const input = page.getByLabel("Message Meridian");
  await input.fill("Check my last payment");
  await input.press("Enter");
  await expect(page.getByText("Stopped")).toBeVisible();
  await expect(
    page.locator(".card .title").filter({ hasText: /Last payment/ }),
  ).toBeVisible();
  await screenshot(page, "06-interrupted");
  await page.getByRole("button", { name: "Engineering", exact: true }).click();
  await page.getByText("Failures", { exact: true }).click();
  const unavailable = page.getByRole("button", {
    name: "Payments unavailable",
  });
  await unavailable.click();
  await expect(unavailable).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Close engineering" }).click();
  await page.getByText("Check failed payments").click();
  await expect(page.getByText("Partial answer")).toBeVisible();
  await page.getByRole("button", { name: "Engineering", exact: true }).click();
  await expect(page.locator(".chart")).toBeVisible();
  await screenshot(page, "09-engineering");
  await page.getByText("Failures", { exact: true }).click();
  await page.getByText("Reset faults").click();
  await expect(page.getByRole("button", { name: "Normal" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.getByRole("button", { name: "Close engineering" }).click();
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(page.getByText(/Fee waiver/)).toBeVisible();
  await page.getByText("Check early payoff").click();
  await expect(page.getByText("Eligible", { exact: true })).toBeVisible();
  await page
    .getByLabel("Customer", { exact: true })
    .selectOption({ label: "Elena Rostova" });
  await expect(page.getByText("Explain my payment")).toHaveCount(0);
  await expect(page.getByText("•••1094")).toBeVisible();
  await page.getByText("Check early payoff").click();
  await expect(page.getByText("Restricted")).toBeVisible();
  await screenshot(page, "08-eligibility");
});
test("card dispute confirmation, no OTP, status refresh and workflow change", async ({
  page,
}) => {
  await page.getByText("Dispute a charge").click();
  await page.getByText("Dispute this charge").click();
  await expect(page.locator(".proposal")).toContainText("$489.00");
  await page.getByRole("button", { name: "Loans", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Switch product" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(page.locator(".proposal")).toContainText("$489.00");
  await screenshot(page, "07-dispute");
  await page.setViewportSize({ width: 1024, height: 720 });
  await expect(page.getByText("Review and confirm")).toBeInViewport({
    ratio: 1,
  });
  await page.getByText("Review and confirm").click();
  await page.getByRole("button", { name: "Confirm request" }).click();
  await expect(page.locator(".ticket")).toBeVisible();
  await expect(page.getByRole("log")).toContainText(
    "Ticket created. Your dispute is awaiting review.",
  );
  await page.getByText("Check request status").click();
  await expect(page.getByText("Request status refreshed.")).toBeVisible();
  await page.getByRole("button", { name: "Loans", exact: true }).click();
  await expect(page.getByText(/Switched to Personal loan/)).toBeVisible();
});
test("shared screen path and compact inspector", async ({ page }) => {
  for (const width of [1280, 1024]) {
    await page.setViewportSize({ width, height: 720 });
    await page.getByText("Explain my payment").click();
    await expect(page.locator(".scenario")).toBeVisible();
    await screenshot(page, "compact-" + width);
    await page
      .getByRole("button", { name: "Engineering", exact: true })
      .click();
    await expect(page.locator(".drawer")).toBeVisible();
    await screenshot(page, "drawer-" + width);
    await page.getByRole("button", { name: "Close engineering" }).click();
    await reset(page);
  }
});

test("at the OTP boundary a lost response recovers an existing ticket", async ({
  page,
}) => {
  await page.getByRole("button", { name: "Engineering", exact: true }).click();
  await page.getByRole("tab", { name: "Failures" }).click();
  const fault = page.getByRole("button", { name: "Lose one receipt response" });
  await fault.click();
  await expect(fault).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Close engineering" }).click();
  const input = page.getByLabel("Message Meridian");
  await input.fill("Request a $1,000 prepayment to reduce payment");
  await input.press("Enter");
  await page.getByText("Review and confirm").click();
  await expect(page.getByRole("dialog")).toContainText("Reduce payment");
  await page.getByText("Confirm request", { exact: true }).click();
  await expect(page.locator(".ticket")).toBeVisible();
  await expect(page.locator(".account .posted")).toHaveCount(1);
  await expect(page.locator(".inbox")).toHaveCount(0);
});
test("a changed amount retires the old review and cancel declines the new one", async ({
  page,
}) => {
  const input = page.getByLabel("Message Meridian");
  await input.fill("Request a $5,000 prepayment to reduce term");
  await input.press("Enter");
  await expect(page.getByText("Review and confirm")).toBeVisible();
  await input.fill("What if $2,000 instead?");
  await input.press("Enter");
  await expect(page.locator(".scenario")).toContainText("$2,000.00");
  await expect(page.getByText("Review and confirm")).toHaveCount(0);
  await page.getByRole("button", { name: /Request .*Reduce payment/ }).click();
  await page.getByText("Review and confirm").click();
  await page.getByText("Cancel", { exact: true }).click();
  await expect(page.getByText("You declined this request")).toBeVisible();
  await expect(page.getByText("You declined this request")).toBeFocused();
  await expect(page.getByText("No open requests")).toBeVisible();
});

test("a refusal retires the proposal and only a new approved callback creates a ticket", async ({
  page,
}) => {
  const input = page.getByLabel("Message Meridian");
  const review = page.getByText("Review and confirm");
  await input.fill("Request a $2,000 prepayment to reduce term");
  await input.press("Enter");
  await expect(review).toBeVisible();
  await input.fill("Don't make a $2,000 extra payment to reduce term");
  await input.press("Enter");
  await expect(
    page.getByRole("log").getByText("I won't submit a request."),
  ).toBeVisible();
  await expect(review).toHaveCount(0);
  await expect(page.getByText("No open requests")).toBeVisible();
  await input.fill("Escalate to an agent");
  await input.press("Enter");
  await review.click();
  await expect(page.getByRole("dialog")).toContainText(
    "Confirm agent follow-up request",
  );
  await page.getByRole("button", { name: "Confirm request" }).click();
  await expect(
    page.getByText("An agent follow-up has been requested."),
  ).toBeVisible();
  await expect(page.locator(".account .posted")).toHaveCount(1);
  await expect(page.locator(".inbox")).toHaveCount(0);
});

test("rapid customer and workflow switching serializes delayed snapshots without 503s or masking real outages", async ({
  page,
}) => {
  const badResponses: string[] = [];
  let inFlightSnapshots = 0;
  let maxConcurrentSnapshots = 0;
  let retiredDuringSnapshot = 0;
  let failNextSnapshot = false;
  let holdNextSnapshot: Promise<void> | null = null;
  let onNextHeldSnapshot: (() => void) | null = null;

  page.on("request", (req) => {
    const url = req.url();
    if (url.includes("/api/account/snapshot")) {
      inFlightSnapshots++;
      maxConcurrentSnapshots = Math.max(
        maxConcurrentSnapshots,
        inFlightSnapshots,
      );
    } else if (url.includes("/api/auth/session") && inFlightSnapshots > 0) {
      retiredDuringSnapshot++;
    }
  });
  page.on("response", (res) => {
    const url = res.url();
    if (url.includes("/api/account/snapshot")) {
      inFlightSnapshots = Math.max(0, inFlightSnapshots - 1);
    }
    if (
      (url.includes("/api/account/snapshot") ||
        url.includes("/api/auth/session")) &&
      res.status() >= 400
    ) {
      badResponses.push(`${res.status()} ${url}`);
    }
  });
  page.on("requestfailed", (req) => {
    if (req.url().includes("/api/account/snapshot")) {
      inFlightSnapshots = Math.max(0, inFlightSnapshots - 1);
    }
  });
  await page.route("**/api/account/snapshot*", async (route) => {
    if (failNextSnapshot) {
      failNextSnapshot = false;
      await route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Account unavailable" }),
      });
      return;
    }
    if (holdNextSnapshot) {
      const gate = holdNextSnapshot;
      const notify = onNextHeldSnapshot;
      holdNextSnapshot = null;
      onNextHeldSnapshot = null;
      notify?.();
      await gate;
    }
    await new Promise((resolve) => setTimeout(resolve, 50));
    const response = await route.fetch();
    await new Promise((resolve) => setTimeout(resolve, 50));
    await route.fulfill({ response });
  });

  const customer = page.getByLabel("Customer", { exact: true });
  const loansTab = page.getByRole("button", { name: "Loans", exact: true });
  const cardsTab = page.getByRole("button", { name: "Cards", exact: true });
  const account = page.locator(".account");

  for (let cycle = 0; cycle < 10; cycle++) {
    await customer.selectOption({ label: "Elena Rostova" });
    await expect(customer).toHaveValue("cust_elena_02");
    await customer.selectOption({ label: "Marcus Vance" });
    await expect(customer).toHaveValue("cust_marcus_01");
    await cardsTab.click();
    await expect(cardsTab).toHaveAttribute("aria-pressed", "true");
  }

  await expect(customer).toBeEnabled();
  await expect(customer).toHaveValue("cust_marcus_01");
  await expect(cardsTab).toHaveAttribute("aria-pressed", "true");
  await expect(account).toContainText("Apex Rewards Visa");
  await expect(account).toContainText("•••4519");
  await expect(account).toContainText("$4,280.00");
  await expect(account).not.toContainText("•••8412");
  await expect(account).not.toContainText("•••1094");
  expect(badResponses).toEqual([]);
  expect(maxConcurrentSnapshots).toBe(1);
  expect(retiredDuringSnapshot).toBe(0);

  await customer.selectOption({ label: "Elena Rostova" });
  await expect(customer).toBeEnabled();
  await expect(account).toContainText("•••1094");
  await expect(account).toContainText("$16,264.81");
  await expect(account).not.toContainText("•••4519");
  await expect(cardsTab).toBeDisabled();
  expect(badResponses).toEqual([]);

  failNextSnapshot = true;
  await customer.selectOption({ label: "Marcus Vance" });
  await expect(customer).toBeEnabled();
  await expect(account.getByRole("alert")).toContainText(
    "We couldn’t load your account.",
  );
  await account.getByRole("button", { name: "Retry account" }).click();
  await expect(account).toContainText("•••8412");
  await expect(account).toContainText("$18,023.23");
  await expect(account).not.toContainText("•••1094");

  const armSnapshotGate = () => {
    let snapshotRequested!: () => void;
    const requested = new Promise<void>((resolve) => {
      snapshotRequested = resolve;
    });
    let release!: () => void;
    holdNextSnapshot = new Promise<void>((resolve) => {
      release = resolve;
    });
    onNextHeldSnapshot = snapshotRequested;
    return { requested, release };
  };

  const disputeChip = page.getByRole("button", { name: /Dispute a charge/ });
  const cardsGate = armSnapshotGate();
  await cardsTab.click();
  await cardsGate.requested;
  await expect(cardsTab).toHaveAttribute("aria-pressed", "true");
  await expect(disputeChip).toBeVisible();
  await expect(disputeChip).toBeDisabled();
  await expect(customer).toBeDisabled();
  cardsGate.release();
  await expect(disputeChip).toBeEnabled();
  await expect(customer).toBeEnabled();
  await expect(account).toContainText("•••4519");

  const startGuide = page.getByRole("button", { name: "Compare loan options" });
  const loansGate = armSnapshotGate();
  await loansTab.click();
  await loansGate.requested;
  await expect(loansTab).toHaveAttribute("aria-pressed", "true");
  await expect(disputeChip).toBeDisabled();
  await expect(startGuide).toHaveCount(0);
  loansGate.release();
  await expect(disputeChip).toBeEnabled();
  await expect(startGuide).toBeVisible();
  await expect(startGuide).toBeEnabled();
  await expect(account).toContainText("•••8412");

  let failNextElenaSession = true;
  let retryPayload: Record<string, unknown> | undefined;
  await page.route("**/api/auth/session", async (route) => {
    const body = route.request().postDataJSON() as
      Record<string, unknown> | undefined;
    if (failNextElenaSession && body?.customer_id === "cust_elena_02") {
      failNextElenaSession = false;
      await route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Demo capacity reached" }),
      });
      return;
    }
    retryPayload = body;
    await route.continue();
  });
  await customer.selectOption({ label: "Elena Rostova" });
  const alert = page.locator(".inline-note.red");
  await expect(alert).toContainText("Demo capacity reached");
  await alert.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(alert).toHaveCount(0);
  await expect(customer).toBeEnabled();
  await expect(customer).toHaveValue("cust_elena_02");
  await expect(account).toContainText("•••1094");
  await expect(account).toContainText("$16,264.81");
  await expect(account).not.toContainText("•••8412");
  expect(retryPayload).toMatchObject({
    customer_id: "cust_elena_02",
    workflow_id: "personal_loans",
  });
});

test("phone guide, approval and receipt fit without sideways scrolling", async ({
  page,
}) => {
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const fits = async () => {
    for (const width of [320, 390, 768]) {
      await page.setViewportSize({ width, height: 844 });
      const overflows = await page.evaluate(() =>
        [
          ...document.querySelectorAll(
            "html,dialog[open],.evidence,table,button,textarea,input",
          ),
        ]
          .filter(
            (el) =>
              el.clientWidth &&
              (el.scrollWidth > el.clientWidth + 2 ||
                el.getBoundingClientRect().right > innerWidth + 1),
          )
          .map((el) => el.tagName + "." + el.className),
      );
      expect(overflows).toEqual([]);
    }
    await page.setViewportSize({ width: 390, height: 844 });
  };
  await fits();
  await button("Compare loan options").click();
  await expect(page.locator(".scenario")).toContainText("$908.90");
  await fits();
  await button("Compare $2,000").click();
  await expect(page.locator(".scenario")).toContainText("$404.40");
  await fits();
  await button("Prepare request").click();
  await button("Review and confirm").click();
  await fits();
  await button("Confirm request").click();
  const code = await page.locator(".inbox code").innerText();
  await fits();
  await page.getByLabel("Digit 1").pressSequentially(code);
  await button("Verify and submit").click();
  await expect(page.locator(".ticket")).toBeVisible();
  await fits();
  await button("Done").click();
  await button("Engineering").click();
  const trace = page.getByRole("tab", { name: "Trace" });
  await trace.focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Policy" })).toBeFocused();
  await button("Close engineering").click();
});

test("verification explains the rolling lock and waits before offering a new review", async ({
  page,
}) => {
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.clock.install();
  await button("Compare loan options").click();
  await button("Compare $2,000").click();
  await button("Prepare request").click();
  await button("Review and confirm").click();
  await button("Confirm request").click();
  const code = await page.locator(".inbox code").innerText();
  for (let i = 0; i < 3; i++) {
    await page
      .getByLabel("Digit 1")
      .pressSequentially(code === "000000" ? "111111" : "000000");
    await button("Verify and submit").click();
    if (i < 2)
      await expect(page.getByLabel("Digit 1")).toHaveAccessibleDescription(
        new RegExp("Attempts remaining · " + (2 - i)),
      );
  }
  await expect(
    page.getByText(/Three incorrect codes\. Start again in/),
  ).toBeVisible();
  await expect(button("Start again")).toBeDisabled();
  await expect(page.locator(".ticket")).toHaveCount(0);
  await page.clock.fastForward(301000);
  await expect(button("Start again")).toBeEnabled();
  await expect(page.getByText(/You can now start again/)).toBeVisible();
  await reset(page);
});

test("the loan selector covers an empty history, missed payment, waiver and final bill", async ({
  page,
}) => {
  const choose = async (label: string) => {
    await page.getByLabel("Customer", { exact: true }).selectOption({ label });
    await expect(page.locator(".person")).toContainText(label);
    await expect(
      page.getByRole("button", { name: "Cards", exact: true }),
    ).toBeDisabled();
  };
  await page.setViewportSize({ width: 390, height: 844 });
  await choose("Priya Shah");
  await expect(page.getByText("No payments yet.")).toBeVisible();
  await page.getByText("Find my last payment").click();
  await expect(page.getByRole("log")).toContainText("No settled payment");
  await choose("Jonah Reed");
  await expect(page.locator(".account")).toContainText("Unresolved");
  await page.getByText("Check failed payments").click();
  await expect(page.getByRole("table")).toContainText("Unresolved");
  await screenshot(page, "unresolved-payment");
  await choose("Nadia Ortiz");
  await expect(page.locator(".account")).toContainText("$577.73");
  await page.getByText("Check early payoff").click();
  await expect(page.getByText("Eligible", { exact: true })).toBeVisible();
  await expect(page.getByText("3.00% fee")).toBeVisible();
  await page.getByText("Check failed payments").click();
  await expect(page.getByRole("log")).toContainText("already been used");
  const input = page.getByLabel("Message Meridian");
  await input.fill(
    "Why did my payment increase and what if I pay $2,000 extra?",
  );
  await input.press("Enter");
  await expect(page.locator(".evidence .scenario")).toBeVisible();
  await expect(page.locator(".evidence")).toContainText("Current installment");
  await expect(page.locator(".evidence .facts.vertical")).toContainText(
    "$542.73",
  );
  await choose("Theo Park");
  await expect(page.locator(".account .amount")).toHaveText("$200.00");
  await input.fill("Request a $250 prepayment to reduce term");
  await input.press("Enter");
  await expect(page.getByRole("log")).toContainText(
    "Check early payoff instead",
  );
  await expect(page.locator(".proposal")).toHaveCount(0);
});

test("card activity selects a merchant and prevents disputes on pending, reversed and expired entries", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 740 });
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await click("Cards");
  await expect(page.getByText("Statement balance")).toBeVisible();
  const review = async (merchant: string) => {
    await click("Activity & requests");
    await click("Review " + merchant + " charge");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.getByRole("heading", { name: merchant })).toBeVisible();
  };
  const dispute = page.getByRole("button", {
    name: "Dispute this charge",
    exact: true,
  });
  await review("Harbor Market");
  await expect(page.getByRole("log")).toContainText("pending");
  await expect(dispute).toHaveCount(0);
  await review("Pine Studio");
  await expect(page.getByRole("log")).toContainText("reversed");
  await expect(dispute).toHaveCount(0);
  await review("Cedar Transit");
  await expect(page.getByRole("log")).toContainText("60-day");
  await expect(dispute).toHaveCount(0);
  await review("Northline Cafe");
  await expect(dispute).toBeVisible();
  await screenshot(page, "merchant-review");
  await dispute.click();
  await expect(page.locator(".proposal")).toContainText("Northline Cafe");
  await expect(page.locator(".proposal")).toContainText("$27.50");
});

test("changing charges retires the prior dispute control and evidence", async ({
  page,
}) => {
  await page.getByRole("button", { name: "Cards", exact: true }).click();
  await page.getByText("Dispute a charge").click();
  const dispute = page.getByRole("button", { name: "Dispute this charge" });
  await expect(dispute).toBeVisible();
  const input = page.getByLabel("Message Meridian");
  await dispute.click();
  await expect(page.locator(".proposal")).toContainText("Apex Cloud Digital");
  await input.fill("Dispute a different charge");
  await input.press("Enter");
  await expect(page.getByRole("log")).toContainText("Which charge do you mean");
  await expect(dispute).toHaveCount(0);
  await expect(page.locator(".proposal")).toHaveCount(0);
  await expect(
    page.getByText(/previous request is no longer active/),
  ).toBeVisible();
  // The charge stays in the ledger, but must leave the active review.
  await expect(page.locator(".account")).toContainText("Apex Cloud Digital");
  await expect(
    page.locator(".evidence .title").filter({ hasText: "Apex Cloud Digital" }),
  ).toHaveCount(0);
  await input.fill("Review the $489 charge");
  await input.press("Enter");
  await expect(dispute).toBeVisible();
  await input.fill("Dispute the Juniper Books charge for $27.50");
  await input.press("Enter");
  await expect(page.locator(".proposal")).toContainText("Juniper Books");
  await expect(
    page.getByRole("heading", { name: "Apex Cloud Digital" }),
  ).toHaveCount(0);
  await input.fill("Something else");
  await input.press("Enter");
  await expect(page.locator(".proposal")).toHaveCount(0);
  await input.fill("Dispute this charge");
  await input.press("Enter");
  await expect(page.getByRole("log")).toContainText("Please give the USD amount");
  await expect(page.locator(".proposal")).toHaveCount(0);
  await expect(dispute).toHaveCount(0);
  await input.fill("Review the $27.50 purchase on December 5");
  await input.press("Enter");
  await expect(
    page.getByRole("heading", { name: "Northline Cafe" }),
  ).toBeVisible();
  await dispute.click();
  await expect(page.locator(".proposal")).toContainText("Northline Cafe");
  await input.fill("Dispute the $489 charge from Open");
  await input.press("Enter");
  await expect(page.locator(".proposal")).toHaveCount(0);
  await expect(dispute).toHaveCount(0);
});

test("resuming a verified review after viewing a receipt restores the same challenge", async ({
  page,
}) => {
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const ask = async (text: string) => {
    await page.getByLabel("Message Meridian").fill(text);
    await page.getByLabel("Message Meridian").press("Enter");
  };
  await ask("Escalate to an agent");
  await button("Review and confirm").click();
  await button("Confirm request").click();
  await expect(page.locator(".account .posted")).toHaveCount(1);
  await ask("Request a $2000 prepayment to reduce term");
  await button("Review and confirm").click();
  await button("Confirm request").click();
  const code = await page.locator(".inbox code").innerText();
  await page.keyboard.press("Escape");
  await page.locator(".account .posted").click();
  await expect(button("Return to pending request")).toBeVisible();
  await ask("Yes");
  await expect(page.locator(".inbox code")).toHaveText(code);
  await expect(page.getByLabel("Digit 1")).toHaveValue("");
  await page.keyboard.press("Escape");
  await expect(page.locator(".account .posted")).toHaveCount(1);
});

test("currency clarification hides old request controls and mobile editing can be canceled", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 760 });
  await page.getByText("Explain my payment").click();
  const edit = page.getByRole("button", { name: /Edit prepayment amount/ });
  await edit.click();
  await page.getByRole("button", { name: "Cancel amount edit" }).click();
  await expect(edit).toBeFocused();
  const input = page.getByLabel("Message Meridian");
  await input.fill("Request a 2000 JPY prepayment to reduce term");
  await input.press("Enter");
  await expect(page.getByRole("log")).toContainText("USD");
  await expect(page.locator(".evidence .scenario, .proposal")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: /Request .*Reduce term/ }),
  ).toHaveCount(0);
});

test("a failed confirmation keeps the error and recovery controls in reach", async ({
  page,
}) => {
  await page.getByText("Dispute a charge").click();
  await page.getByText("Dispute this charge").click();
  await page.getByText("Review and confirm").press("Enter");
  await page.route("**/api/actions/*/confirm", (route) =>
    route.fulfill({ status: 503, json: { detail: "Please try again." } }),
  );
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Confirm request" }).press("Enter");
  const error = dialog.getByRole("alert");
  await expect(error).toHaveText("Please try again.");
  await expect(error).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByText("Review and confirm")).toBeFocused();
  await expect(page.locator(".ticket")).toHaveCount(0);
});

test("an expired approval closes the review without retrying", async ({
  page,
}) => {
  await page.getByText("Dispute a charge").click();
  await page.getByText("Dispute this charge").click();
  await page.getByText("Review and confirm").click();
  await page.route("**/api/actions/*/confirm", (route) =>
    route.fulfill({ status: 401, json: { detail: "Session expired" } }),
  );
  await page.getByRole("button", { name: "Confirm request" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText(/The demo session ended/)).toBeVisible();
  const restart = page.getByRole("button", { name: "Start a new session" });
  await expect(restart).toBeFocused();
  await expect(restart).toHaveAccessibleDescription(/The demo session ended/);
});
