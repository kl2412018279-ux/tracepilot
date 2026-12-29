import { expect, type Page, test } from "@playwright/test";

async function signIn(page: Page, name: "Dana" | "Riley" | "Vic") {
  await page.context().clearCookies();
  await page.goto("/login");
  await page.getByRole("button", { name: `Continue as ${name}` }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
}

/** Saves a documentation screenshot when `SCREENSHOTS` names a directory. */
async function shot(page: Page, name: string) {
  if (process.env.SCREENSHOTS)
    await page.screenshot({ path: `${process.env.SCREENSHOTS}/${name}.png`, animations: "disabled" });
}

const fact = (page: Page, label: string) => page.getByRole("listitem").filter({ hasText: label });

async function validationMode(page: Page) {
  const response = await page.request.get("/api/backend/settings");
  return ((await response.json()) as { validation_mode: string }).validation_mode;
}

/** Dana triggers the timeout, investigates it and has a patch prepared. Ends on the patch page. */
async function patchFromTimeout(page: Page) {
  await signIn(page, "Dana");
  await page.getByRole("button", { name: "Trigger: Shipment bookings fail with 504" }).click();
  await expect(page.getByRole("heading", { name: "Report", exact: true })).toBeVisible();
  await expect(page.getByText("Not investigated yet.")).toBeVisible();
  await page.getByRole("button", { name: "Start investigation" }).click();

  await expect(page.getByRole("heading", { name: "Conclusion" })).toBeVisible();
  const propose = page.getByRole("button", { name: "Propose patch" });
  await expect(propose).toBeVisible();
  await expect(page.getByText("rules, not AI").first()).toBeVisible();
  await expect(page.getByText(/freightflow\/payments\.py:\d+/).first()).toBeVisible();
  await shot(page, "investigation");

  // A cited evidence reference leads to the collected evidence.
  const reference = page.getByRole("article").getByRole("link").first();
  const target = await reference.getAttribute("href");
  await reference.click();
  await expect(page.locator(target ?? "missing")).toBeInViewport();

  await propose.click();
  await expect(page.getByRole("heading", { name: "What has happened" })).toBeVisible();
  await expect(fact(page, "Patch generated")).toContainText("yes");
  await expect(fact(page, "Tests executed")).toContainText("no");
}

async function approveAsRiley(page: Page, unvalidated: boolean) {
  await page.getByRole("button", { name: "Request approval" }).click();
  // The requester cannot approve their own request.
  await expect(page.getByText(/Waiting for a reviewer/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve…" })).toHaveCount(0);
  const patch = page.url();

  await signIn(page, "Riley");
  await page.goto("/approvals");
  await shot(page, "approvals");
  await page.goto(patch);
  await page.getByRole("button", { name: "Approve…" }).click();
  const confirm = page.getByRole("button", { name: "Approve patch" });
  if (unvalidated) {
    await expect(confirm).toBeDisabled();
    await page.getByRole("checkbox").check();
  }
  await confirm.click();
  await expect(fact(page, "Approved by a person")).toContainText("yes");
  await expect(fact(page, "Pushed, merged or deployed")).toContainText("no");
}

test("review-only: incident to approval without running generated code", async ({ page }) => {
  await patchFromTimeout(page);
  test.skip((await validationMode(page)) !== "review_only", "the server allows sandbox validation");
  await expect(page.getByText(/never executes generated code/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Run tests in sandbox" })).toHaveCount(0);
  await approveAsRiley(page, true);
  await expect(fact(page, "Tests passed as expected")).toContainText("no");
});

test("sandbox: the patch is tested before and after, then approved", async ({ page }) => {
  await signIn(page, "Dana");
  test.skip((await validationMode(page)) !== "docker", "the server is in review-only mode");
  await patchFromTimeout(page);
  await page.getByRole("button", { name: "Run tests in sandbox" }).click();
  await expect(fact(page, "Tests passed as expected")).toContainText("yes", { timeout: 60_000 });
  await expect(fact(page, "Approved by a person")).toContainText("no");
  await expect(page.getByText("validation: passed")).toBeVisible();
  await shot(page, "patch");
  await approveAsRiley(page, false);
});

test("an unexplained incident ends without a root cause", async ({ page }) => {
  await signIn(page, "Dana");
  await page.getByRole("button", { name: "Trigger: Customer reports slow booking" }).click();
  await page.getByRole("button", { name: "Start investigation" }).click();
  await expect(page.getByText(/does not support a root cause/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Propose patch" })).toHaveCount(0);
  await page.goto("/");
  await expect(page.getByText("Loading")).toHaveCount(0);
  await shot(page, "dashboard");
});

test("a viewer can read but not act", async ({ page }) => {
  await signIn(page, "Vic");
  await expect(page.getByRole("button", { name: /^Trigger/ }).first()).toBeDisabled();
  await page.goto("/incidents/new");
  await expect(page.getByRole("main").getByRole("button", { name: "Report incident" })).toBeDisabled();
  const response = await page.request.post("/api/backend/demo/scenarios/payment-timeout/trigger", {
    headers: { origin: new URL(page.url()).origin },
  });
  expect(response.status()).toBe(403);
});

test("incidents can be reported, found and resolved by hand", async ({ page }) => {
  const title = `Manual report ${Date.now()}`;
  await signIn(page, "Dana");
  await page.goto("/incidents/new");
  await page.getByLabel("Title").fill(title);
  await page.getByLabel("Started (local time)").fill("2026-01-01T10:00");
  await page.getByLabel("Ended (local time)").fill("2026-01-01T09:00");
  await page.getByRole("main").getByRole("button", { name: "Report incident" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
  await page.getByLabel("Ended (local time)").fill("2026-01-01T11:00");
  await page.getByRole("main").getByRole("button", { name: "Report incident" }).click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
  await page.getByRole("button", { name: "Resolve" }).click();
  await expect(page.getByRole("button", { name: "Reopen" })).toBeVisible();
  await page.goto("/incidents");
  await page.getByLabel("search").fill(title);
  await expect(page.getByRole("link", { name: title })).toBeVisible();
  await expect(page.getByText("1 in total")).toBeVisible();
});

test("evaluation results can be read down to a single trace", async ({ page }) => {
  await signIn(page, "Vic");
  await page.goto("/evaluations");
  await expect(page.getByText("Loading")).toHaveCount(0);
  const run = page.getByRole("row").filter({ hasNotText: "not finished" }).getByRole("link").first();
  test.skip((await run.count()) === 0, "no evaluation run stored; run `make eval` first");
  await run.click();
  await expect(page.getByText(/used fixed rules, not an AI model/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Metrics" })).toBeVisible();
  await shot(page, "evaluation");
  await page.getByRole("link", { name: "Trace", exact: true }).first().click();
  await expect(page.getByRole("heading", { name: /^Investigation:/ })).toBeVisible();
});

test("signed-out and cross-site requests are refused", async ({ page }) => {
  await page.goto("/incidents");
  await expect(page).toHaveURL(/\/login$/);
  await signIn(page, "Dana");
  const forged = await page.request.post("/api/backend/demo/scenarios/payment-timeout/trigger", {
    headers: { origin: "https://attacker.example" },
  });
  expect(forged.status()).toBe(403);
  const cookies = await page.context().cookies();
  expect(cookies.find((c) => c.name === "tracepilot_session")).toMatchObject({ httpOnly: true, sameSite: "Strict" });
});
