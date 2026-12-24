import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import type {
  TrainingCandidate,
  TrainingCorrection,
} from "../src/lib/training";

type Operation = {
  id: string;
  task_id: string;
  version: number;
  inputs: {
    to: string;
    subject: string;
    body: string;
    idempotency_key: string;
  };
};

type State = {
  owner: { email: string; invite_url: string };
  staff: { email: string; invite_url: string; magic_url: string };
  legacy_unknown: { id: string; actor: string; decision_type: string };
  shadow_task_id: string;
  shadow_money_task_id: string;
  related_task_id: string;
  training_legacy_correction_id: string;
  training_protected_files: string[];
  operations: Record<
    "approve" | "reject" | "stale" | "concurrent_edit",
    Operation
  >;
  sends: string;
};

test("owner enrols a passkey, reviews exact approvals and sees evidence-bound completion", async ({
  page,
  context,
}) => {
  const state = JSON.parse(
    fs.readFileSync(path.resolve("test-results/browser-state.json"), "utf8"),
  ) as State;
  const origin = new URL(state.owner.invite_url).origin;
  let acceptedTrainingId = "";
  const sends = () =>
    fs.existsSync(state.sends)
      ? fs
          .readFileSync(state.sends, "utf8")
          .trim()
          .split("\n")
          .filter(Boolean)
          .map((line) => JSON.parse(line))
      : [];
  const authenticator = await context.newCDPSession(page);
  await authenticator.send("WebAuthn.enable");
  await authenticator.send("WebAuthn.addVirtualAuthenticator", {
    options: {
      protocol: "ctap2",
      transport: "internal",
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  });

  await test.step("signed-out routes are protected by the real API", async () => {
    await page.goto("/approvals");
    await expect(page).toHaveURL(/\/auth\/login/);
    expect((await page.request.get("/v1/approvals")).status()).toBe(401);
    expect((await page.request.get("/v1/tasks")).status()).toBe(401);
    expect((await page.request.get("/v1/training/corrections")).status()).toBe(
      401,
    );
  });

  await test.step("fresh owner invite enrols and authenticates a real virtual passkey", async () => {
    await page.goto(state.owner.invite_url);
    const registration = page.waitForResponse(
      "**/v1/auth/passkey/register/finish",
    );
    await page.getByRole("button", { name: "Create passkey" }).click();
    expect((await registration).status()).toBe(201);
    await expect(
      page.getByRole("heading", { name: "Passkey created" }),
    ).toBeVisible();
    await page.getByRole("link", { name: "Continue to sign in" }).click();
    await page.getByLabel("Email address").fill(state.owner.email);
    const login = page.waitForResponse("**/v1/auth/passkey/login/finish");
    await page.getByRole("button", { name: "Sign in with passkey" }).click();
    expect((await login).status()).toBe(200);
    await expect(
      page.getByRole("heading", { name: "Approvals", exact: true }),
    ).toBeVisible();
    expect((await page.request.get("/v1/auth/me")).status()).toBe(200);
    const session = (await context.cookies()).find(
      (cookie) => cookie.name === "biz_session",
    );
    expect(session?.httpOnly).toBe(true);
    expect(session?.sameSite).toBe("Lax");
  });

  await test.step("review shows the exact pending message and version", async () => {
    const operation = state.operations.approve;
    await page.goto(`/approvals/${operation.id}`);
    await expect(
      page.getByText(operation.inputs.to, { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText(operation.inputs.subject, { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText(operation.inputs.body, { exact: true }),
    ).toBeVisible();
    await expect(page.locator("img")).toHaveCount(0);
    await expect(
      page.getByRole("heading", { name: "Send a reply", exact: true }),
    ).toBeVisible();
    // The request that started it is beside the reply, and ids stay out of the way.
    await expect(
      page.getByRole("region", { name: "What started this" }),
    ).toContainText("Please reply.");
    const key = page.getByText(operation.inputs.idempotency_key, {
      exact: true,
    });
    await expect(key).toHaveCount(0);
    await page.getByText("Technical details", { exact: true }).click();
    await expect(key).toBeVisible();
    await page.getByText("Technical details", { exact: true }).click();
    await expect(
      page.getByRole("button", { name: "Approve version 1" }),
    ).toBeVisible();
    expect(sends()).toHaveLength(0);
    const crossOrigin = await page.request.post(
      `/v1/approvals/${operation.id}/approve`,
      {
        data: { version: 1 },
        headers: { Origin: "https://outside.example.invalid" },
      },
    );
    expect(crossOrigin.status()).toBe(403);
    expect(sends()).toHaveLength(0);
    await page.screenshot({
      path: "test-results/owner-console-desktop.png",
      fullPage: true,
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/approvals");
    await expect(
      page.getByRole("heading", { name: "Approvals", exact: true }),
    ).toBeVisible();
    await page.screenshot({
      path: "test-results/owner-console-mobile.png",
      fullPage: true,
    });
    const mobile = await page.evaluate(() => ({
      document: document.documentElement.scrollWidth,
      viewport: window.innerWidth,
      overflowing: Array.from(document.querySelectorAll("body *"))
        .filter(
          (element) =>
            element.getBoundingClientRect().right > window.innerWidth + 1,
        )
        .slice(0, 20)
        .map((element) => ({
          tag: element.tagName,
          class: element.className,
          right: element.getBoundingClientRect().right,
        })),
    }));
    expect
      .soft(mobile.document, JSON.stringify(mobile))
      .toBeLessThanOrEqual(mobile.viewport);
    await page.setViewportSize({ width: 1440, height: 1000 });
  });

  await test.step("shadow preparation appears without a pending approval", async () => {
    await page.goto(`/tasks/${state.shadow_task_id.toUpperCase()}`);
    await expect(
      page.getByRole("heading", { name: "Prepared, not sent", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText("demo_desk.send_reply", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText("Policy would have asked for approval", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText(": <b>First reply</b> needs the owner", { exact: true }),
    ).toBeVisible();
    await expect(page.locator("main b")).toHaveCount(0);
    await expect(
      page.getByRole("heading", { name: "Waiting for your decision" }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("heading", { name: "Message sent", exact: true }),
    ).toHaveCount(0);
    const task = await (
      await page.request.get(`/v1/tasks/${state.shadow_task_id}`)
    ).json();
    expect(task.status).toBe("open");
    const activity = await (
      await page.request.get(`/v1/tasks/${state.shadow_task_id}/activity`)
    ).json();
    expect(
      activity.filter(
        (event: { kind: string; task_id: string | null }) =>
          event.kind === "shadow.suppressed" &&
          event.task_id === state.shadow_task_id,
      ),
    ).toHaveLength(1);
    expect(sends()).toHaveLength(0);
    await page.screenshot({
      path: "test-results/owner-console-shadow-desktop.png",
      fullPage: true,
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(
      page.getByRole("navigation", { name: "Main navigation" }),
    ).not.toBeInViewport();
    await expect(
      page.getByRole("heading", { name: "Prepared, not sent", exact: true }),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: "test-results/owner-console-shadow-mobile.png",
      fullPage: true,
      animations: "disabled",
    });
    await page.setViewportSize({ width: 1440, height: 1000 });
  });

  await test.step("shared shadow evidence does not claim another meeting was prepared", async () => {
    await page.goto(`/tasks/${state.related_task_id}`);
    await expect(
      page.getByRole("heading", { name: "Related meeting task", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText("Shared job evidence", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Prepared, not sent", exact: true }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("heading", { name: "Shadow suppressed", exact: true }),
    ).toHaveCount(1);
    expect(sends()).toHaveLength(0);
  });

  await test.step("canonical task identifiers retain linked approvals", async () => {
    const operation = state.operations.approve;
    await page.goto(`/tasks/${operation.task_id.toUpperCase()}`);
    await expect(
      page.locator(".detail-sidebar").getByRole("link", {
        name: "Send a reply",
        exact: true,
      }),
    ).toHaveAttribute("href", `/approvals/${operation.id}`);
  });

  await test.step("money suppression shows its actual verdict without claiming a payment", async () => {
    await page.goto(`/tasks/${state.shadow_money_task_id}`);
    await expect(
      page.getByRole("heading", {
        name: "Money action held back",
        exact: true,
      }),
    ).toBeVisible();
    await expect(
      page.getByText("payables.bank_change_confirm", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText("Policy would have blocked it", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText(": Supplier callback is not verified", { exact: true }),
    ).toBeVisible();
    expect(sends()).toHaveLength(0);
  });

  await test.step("UI approval completes once with linked evidence", async () => {
    const operation = state.operations.approve;
    await page.goto(`/approvals/${operation.id}`);
    const approval = page.waitForResponse(
      `**/v1/approvals/${operation.id}/approve`,
    );
    await page.getByRole("button", { name: "Approve version 1" }).click();
    expect((await approval).status()).toBe(200);
    await expect.poll(() => sends().length).toBe(1);
    expect(sends()[0]).toEqual({
      key: operation.inputs.idempotency_key,
      to: [operation.inputs.to],
      subject: operation.inputs.subject,
      body: operation.inputs.body,
    });
    await expect
      .poll(
        async () =>
          (
            await (
              await page.request.get(`/v1/tasks/${operation.task_id}`)
            ).json()
          ).status,
      )
      .toBe("done");
    await page.goto(`/tasks/${operation.task_id}`);
    await expect(page.getByText("Done", { exact: true }).first()).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Approved", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Message sent", exact: true }),
    ).toBeVisible();
    const activity = await (
      await page.request.get(`/v1/tasks/${operation.task_id}/activity`)
    ).json();
    expect(activity.map((event: { kind: string }) => event.kind)).toEqual(
      expect.arrayContaining(["approval.granted", "packet:message.sent"]),
    );
    await page.screenshot({
      path: "test-results/owner-console-evidence.png",
      fullPage: true,
    });
    await page.reload();
    const retry = await page.request.post(
      `/v1/approvals/${operation.id}/approve`,
      {
        data: { version: 1 },
        headers: { Origin: origin },
      },
    );
    expect(retry.status()).toBe(409);
    expect(sends()).toHaveLength(1);
  });

  await test.step("rejection leaves its task open and sends nothing", async () => {
    const operation = state.operations.reject;
    await page.goto(`/approvals/${operation.id}`);
    const rejection = page.waitForResponse(
      `**/v1/approvals/${operation.id}/reject`,
    );
    await page.getByRole("button", { name: "Reject request" }).click();
    await page
      .getByLabel(/Reason for rejection/)
      .fill("Reviewed and declined in browser acceptance.");
    await page.getByRole("button", { name: "Confirm rejection" }).click();
    expect((await rejection).status()).toBe(200);
    await expect
      .poll(
        async () =>
          (
            await (
              await page.request.get(`/v1/approvals/${operation.id}`)
            ).json()
          ).status,
      )
      .toBe("rejected");
    const task = await (
      await page.request.get(`/v1/tasks/${operation.task_id}`)
    ).json();
    expect(task.status).toBe("open");
    expect(sends()).toHaveLength(1);
    // Deciding leads straight on to the next request that is waiting.
    await expect(
      page.getByRole("link", { name: "Next request" }),
    ).toHaveAttribute("href", /^\/approvals\/[0-9a-f-]+$/);
  });

  await test.step("the owner closes the task a rejection left open", async () => {
    const operation = state.operations.reject;
    await page.goto("/tasks");
    await page
      .getByRole("region", { name: "Task list" })
      .locator(`a[href="/tasks/${operation.task_id}"]`)
      .click();
    await expect(page.getByText("Needs you", { exact: true })).toBeVisible();
    await expect(
      page.getByText("The request was rejected, so the role stopped here."),
    ).toBeVisible();
    await page.getByRole("button", { name: "Close task" }).click();
    await expect(
      page.getByText("Say in one line how this was dealt with."),
    ).toBeVisible();
    const how = "Rang them <b>myself</b>.";
    await page.getByLabel("What happened, in one line").fill(how);
    const closing = page.waitForResponse(
      `**/v1/tasks/${operation.task_id}/close`,
    );
    await page.getByRole("button", { name: "Close task" }).click();
    expect((await closing).status()).toBe(200);
    await expect(page.getByText("Closed", { exact: true })).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Task closed", exact: true }),
    ).toBeVisible();
    await expect(page.getByText(how, { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Close task" })).toHaveCount(
      0,
    );
    expect(sends()).toHaveLength(1);
  });

  await test.step("a failure is visible on every page until the owner clears it", async () => {
    const light = page.getByRole("link", { name: /^System health:/ });
    await expect(light).toHaveAccessibleName("System health: 1 problem");
    await light.click();
    const open = page.getByRole("region", { name: "Open problems" });
    await expect(open).toContainText("Collecting voicemail isn’t working");
    await expect(open.locator("b")).toHaveCount(0);
    await page.screenshot({
      path: "test-results/owner-console-health.png",
      fullPage: true,
    });
    await open.getByRole("button", { name: /^Clear:/ }).click();
    await expect(open).toContainText("Nothing to look at");
    await expect(
      page.getByRole("region", { name: "Recently cleared" }),
    ).toContainText("Cleared by the owner");
    await expect(light).not.toHaveAccessibleName(/problem/);
  });

  await test.step("a stale card gets a real 409 and reloads the new version", async () => {
    const operation = state.operations.stale;
    await page.goto(`/approvals/${operation.id}`);
    await expect(
      page.getByRole("button", { name: "Approve version 1" }),
    ).toBeVisible();
    const changed = {
      ...operation.inputs,
      body: "Edited by another owner session.",
    };
    const edit = await page.request.post(`/v1/approvals/${operation.id}/edit`, {
      data: {
        version: 1,
        inputs: changed,
        reason: "Another owner session corrected the body.",
        severity: "factual",
      },
      headers: { Origin: origin },
    });
    expect(edit.status()).toBe(200);
    expect((await edit.json()).version).toBe(2);
    const staleEdit = await page.request.post(
      `/v1/approvals/${operation.id}/edit`,
      {
        data: {
          inputs: { ...operation.inputs, body: "A second editor." },
          version: 1,
        },
        headers: { Origin: origin },
      },
    );
    expect(staleEdit.status()).toBe(409); // two editors can't overwrite each other
    const stale = page.waitForResponse(
      `**/v1/approvals/${operation.id}/approve`,
    );
    await page.getByRole("button", { name: "Approve version 1" }).click();
    expect((await stale).status()).toBe(409);
    await expect(
      page.getByRole("alert").filter({
        hasText: "This request changed while you were reviewing it.",
      }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Approve version 2" }),
    ).toBeVisible();
    await expect(page.getByText(changed.body, { exact: true })).toBeVisible();
    expect(sends()).toHaveLength(1);
  });

  await test.step("two stale editing tabs preserve the recipient correction until the latest version is reviewed", async () => {
    const operation = state.operations.concurrent_edit;
    const recipient = "corrected-recipient@example.invalid";
    const secondBody = "Body corrected in the other owner tab.";
    const firstReason = "The reply must go to the corrected recipient.";
    await page.goto(`/approvals/${operation.id}`);
    await page.getByRole("button", { name: "Edit proposal" }).click();
    await page
      .getByRole("textbox", { name: "To", exact: true })
      .fill(recipient);
    await page.getByLabel("Reason, in one line").fill(firstReason);
    await page.getByRole("radio", { name: /A fact was wrong/ }).check();
    const other = await context.newPage();
    try {
      await other.goto(`/approvals/${operation.id}`);
      await other.getByRole("button", { name: "Edit proposal" }).click();
      await other
        .getByRole("textbox", { name: "Message", exact: true })
        .fill(secondBody);
      await other
        .getByLabel("Reason, in one line")
        .fill("The other tab corrected the body.");
      await other.getByRole("radio", { name: /A fact was wrong/ }).check();
      const otherSave = other.waitForResponse(
        `**/v1/approvals/${operation.id}/edit`,
      );
      await other.getByRole("button", { name: "Save as version 2" }).click();
      expect((await otherSave).status()).toBe(200);
      const beforeConflict = await (
        await page.request.get("/v1/corrections?limit=100")
      ).json();
      const staleSave = page.waitForResponse(
        `**/v1/approvals/${operation.id}/edit`,
      );
      await page.getByRole("button", { name: "Save as version 2" }).click();
      const conflict = await staleSave;
      expect(conflict.status()).toBe(409);
      expect(conflict.request().postDataJSON().version).toBe(1);
      await expect(
        page
          .getByRole("alert")
          .filter({ hasText: "Your unsaved changes are kept." }),
      ).toBeVisible();
      await expect(
        page.getByRole("textbox", { name: "To", exact: true }),
      ).toHaveValue(recipient);
      await expect(page.getByLabel("Reason, in one line")).toHaveValue(
        firstReason,
      );
      await expect(
        page.getByRole("radio", { name: /A fact was wrong/ }),
      ).toBeChecked();
      await expect(
        page.getByRole("button", { name: "Save as version 2" }),
      ).toBeDisabled();
      const afterConflict = await (
        await page.request.get("/v1/corrections?limit=100")
      ).json();
      expect(
        afterConflict.filter(
          (item: { op_id: string }) => item.op_id === operation.id,
        ),
      ).toEqual(
        beforeConflict.filter(
          (item: { op_id: string }) => item.op_id === operation.id,
        ),
      );
      await page.getByRole("button", { name: "Load latest version" }).click();
      const latest = page.getByRole("region", {
        name: "Latest saved proposal",
      });
      await expect(latest).toContainText("Latest saved version 2");
      await expect(latest.getByText(secondBody, { exact: true })).toBeVisible();
      await expect(
        page.getByRole("textbox", { name: "To", exact: true }),
      ).toHaveValue(recipient);
      await expect(
        page.getByRole("button", { name: "Save as version 2" }),
      ).toBeDisabled();
      await page
        .getByRole("button", { name: "Use latest version and keep my changes" })
        .click();
      await expect(
        page.getByRole("textbox", { name: "Message", exact: true }),
      ).toHaveValue(secondBody);
      await expect(
        page.getByRole("textbox", { name: "To", exact: true }),
      ).toHaveValue(recipient);
      const resolvedSave = page.waitForResponse(
        `**/v1/approvals/${operation.id}/edit`,
      );
      await page.getByRole("button", { name: "Save as version 3" }).click();
      const saved = await resolvedSave;
      expect(saved.status()).toBe(200);
      expect(saved.request().postDataJSON()).toEqual({
        version: 2,
        inputs: { ...operation.inputs, to: recipient, body: secondBody },
        reason: firstReason,
        severity: "factual",
      });
      const current = await (
        await page.request.get(`/v1/approvals/${operation.id}`)
      ).json();
      expect(current.inputs.to).toBe(recipient);
      expect(current.inputs.body).toBe(secondBody);
      expect(current.status).toBe("pending");
      expect(sends()).toHaveLength(1);
    } finally {
      await other.close();
    }
  });

  const noSidewaysScroll = async () => {
    const size = await page.evaluate(() => ({
      document: document.documentElement.scrollWidth,
      viewport: window.innerWidth,
    }));
    expect
      .soft(size.document, JSON.stringify(size))
      .toBeLessThanOrEqual(size.viewport);
  };
  // Desktop and phone screenshots of the current page, checking the phone layout fits.
  const screenshots = async (name: string) => {
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: `test-results/${name}-desktop.png`,
      fullPage: true,
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.locator(".sidebar")).toBeHidden();
    await page.evaluate(() => window.scrollTo(0, 0));
    await noSidewaysScroll();
    await page.screenshot({
      path: `test-results/${name}-mobile.png`,
      fullPage: true,
    });
    await page.setViewportSize({ width: 1440, height: 1000 });
  };
  const banner = page.getByRole("alert", { name: "Paused" });
  const edited =
    "Corrected in the browser: <b>plain text</b> & the right date.";
  const editReason = "The draft gave the wrong date.";

  await test.step("pausing shows the banner everywhere and blocks approval until resumed", async () => {
    const operation = state.operations.stale;
    await page.goto(`/approvals/${operation.id}`);
    await expect(
      page.getByRole("button", { name: "Approve version 2" }),
    ).toBeEnabled();
    await expect(banner).toHaveCount(0);

    // Paused from elsewhere while this card is open: the refusal reads as paused, not as stale.
    const elsewhere = await page.request.post("/v1/control/pause", {
      data: { reason: "Paused from another session." },
      headers: { Origin: origin },
    });
    expect((await elsewhere.json()).paused).toBe(true);
    const refused = page.waitForResponse(
      `**/v1/approvals/${operation.id}/approve`,
    );
    await page.getByRole("button", { name: "Approve version 2" }).click();
    const refusal = await refused;
    expect(refusal.status()).toBe(409);
    expect((await refusal.json()).detail).toMatch(/^paused/);
    await expect(
      page
        .getByRole("alert")
        .filter({ hasText: "Everything is paused, so this was not approved." }),
    ).toBeVisible();
    await expect(
      page.getByText("This request changed while you were reviewing it."),
    ).toHaveCount(0);
    await expect(banner).toContainText("Paused from another session.");
    await banner.getByRole("button", { name: "Resume" }).click();
    await expect(banner).toHaveCount(0);

    // Paused from the header, with one confirmation and a reason.
    await page.getByRole("button", { name: "Pause everything" }).click();
    const dialog = page.getByRole("dialog", { name: "Pause everything?" });
    await expect(dialog).toBeVisible();
    expect((await (await page.request.get("/v1/control")).json()).paused).toBe(
      false,
    );
    await dialog
      .getByLabel(/Reason/)
      .fill("Checking a wrong reply <i>first</i>.");
    await dialog.getByRole("button", { name: "Pause everything now" }).click();
    await expect(banner).toContainText("Everything is paused");
    await expect(banner).toContainText("Paused by the owner on");
    await expect(banner).toContainText(
      "Reason: Checking a wrong reply <i>first</i>.",
    );
    await expect(banner.locator("i")).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Approve version 2" }),
    ).toBeDisabled();
    await expect(
      page.getByText("Everything is paused, so nothing can be approved."),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Edit proposal" }),
    ).toBeEnabled();
    await expect(
      page.getByRole("button", { name: "Reject request" }),
    ).toBeEnabled();
    const blocked = await page.request.post(
      `/v1/approvals/${operation.id}/approve`,
      {
        data: { version: 2 },
        headers: { Origin: origin },
      },
    );
    expect(blocked.status()).toBe(409);
    expect((await blocked.json()).detail).toMatch(/^paused/);
    expect(sends()).toHaveLength(1);
    await screenshots("owner-console-paused");
    for (const path of ["/approvals", "/tasks", "/scorecard"]) {
      await page.goto(path);
      await expect(banner).toContainText("Everything is paused");
    }

    await page.goto(`/approvals/${operation.id}`);
    await banner.getByRole("button", { name: "Resume" }).click();
    await expect(banner).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Approve version 2" }),
    ).toBeEnabled();
    expect((await (await page.request.get("/v1/control")).json()).paused).toBe(
      false,
    );
    expect(sends()).toHaveLength(1);
  });

  await test.step("an edit with a reason and severity becomes the version that is approved and sent", async () => {
    const operation = state.operations.stale;
    await page.goto(`/approvals/${operation.id}`);
    await page.getByRole("button", { name: "Edit proposal" }).click();
    await expect(
      page.getByRole("textbox", { name: "Message", exact: true }),
    ).toHaveValue("Edited by another owner session.");
    await expect(page.locator("#edit-to")).toHaveValue(operation.inputs.to);
    await expect(page.locator("#edit-idempotency_key")).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: /^Approve version/ }),
    ).toHaveCount(0);

    // Reason and severity are both required before anything is sent to the API.
    let editCalls = 0;
    page.on("request", (request) => {
      if (request.url().endsWith(`/v1/approvals/${operation.id}/edit`))
        editCalls += 1;
    });
    await page
      .getByRole("textbox", { name: "Message", exact: true })
      .fill(edited);
    await page.getByRole("button", { name: "Save as version 3" }).click();
    await expect(
      page.getByText("Say in one line why you changed it."),
    ).toBeVisible();
    await page.getByLabel("Reason, in one line").fill(editReason);
    await expect(
      page.getByText("Say in one line why you changed it."),
    ).toHaveCount(0);
    await page.getByRole("button", { name: "Save as version 3" }).click();
    await expect(
      page.getByText("Choose what kind of change this was."),
    ).toBeVisible();
    expect(editCalls).toBe(0);
    await expect(page.getByRole("radio")).toHaveCount(3);
    await page.getByRole("radio", { name: /A fact was wrong/ }).check();
    await expect(
      page.getByText("Choose what kind of change this was."),
    ).toHaveCount(0);
    await screenshots("owner-console-edit");

    const saving = page.waitForResponse(`**/v1/approvals/${operation.id}/edit`);
    await page.getByRole("button", { name: "Save as version 3" }).click();
    const saved = await saving;
    expect(saved.status()).toBe(200);
    expect(saved.request().postDataJSON()).toEqual({
      version: 2,
      inputs: { ...operation.inputs, body: edited },
      reason: editReason,
      severity: "factual",
    });
    const card = await saved.json();
    expect(card.version).toBe(3);
    expect(card.status).toBe("pending");
    expect(editCalls).toBe(1);
    await expect(
      page.getByRole("status").filter({ hasText: "saved as version 3" }),
    ).toBeVisible();
    await expect(page.getByText(edited, { exact: true })).toBeVisible();
    await expect(page.locator("main b")).toHaveCount(0);
    expect(sends()).toHaveLength(1);

    const approval = page.waitForResponse(
      `**/v1/approvals/${operation.id}/approve`,
    );
    await page.getByRole("button", { name: "Approve version 3" }).click();
    const approved = await approval;
    expect(approved.status()).toBe(200);
    expect(approved.request().postDataJSON()).toEqual({ version: 3 });
    await expect.poll(() => sends().length).toBe(2);
    expect(sends()[1]).toEqual({
      key: operation.inputs.idempotency_key,
      to: [operation.inputs.to],
      subject: operation.inputs.subject,
      body: edited,
    });
  });

  await test.step("the scorecard shows the measured record and the correction", async () => {
    await page.goto("/scorecard");
    await expect(
      page.getByRole("heading", { name: "Scorecard" }),
    ).toBeVisible();
    const report = await (await page.request.get("/v1/metrics?days=28")).json();
    expect(report.serious_errors).toBeNull();
    expect(report.recorded_demotions).toBeGreaterThanOrEqual(0);
    await expect(
      page
        .locator(".stat-card")
        .filter({ hasText: "Serious errors" })
        .getByText("Not measured yet", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText(`Recorded demotions: ${report.recorded_demotions}.`, {
        exact: false,
      }),
    ).toBeVisible();
    const totals = {
      proposals: 0,
      approved_unchanged: 0,
      approved_with_errors: 0,
      rejected: 0,
    };
    for (const row of report.decision_types.filter(
      (row: { role: string }) => row.role === "demo_clerk",
    ))
      for (const key of Object.keys(totals) as (keyof typeof totals)[])
        totals[key] += row[key];
    expect(totals).toEqual({
      proposals: 5,
      approved_unchanged: 1,
      approved_with_errors: 1,
      rejected: 2,
    });
    const table = page.getByRole("region", {
      name: "Results by role and type of decision",
    });
    await expect(table.getByRole("row")).toHaveCount(
      report.decision_types.length + 1,
    );
    for (const heading of [
      "Proposed",
      "Approved as is",
      "Wording-only edits",
      "Approved with errors",
      "Approved with unknown history",
      "Rejected",
      "Waiting",
      "Approved as is rate",
      "Error-free rate",
    ])
      await expect(
        table.getByRole("columnheader", { name: heading, exact: true }),
      ).toBeVisible();
    for (const label of [
      "Tasks completed",
      "Serious errors",
      "Cost per task",
      "Time saved",
    ])
      await expect(page.getByText(label, { exact: true })).toBeVisible();

    const corrections = await (
      await page.request.get("/v1/corrections?limit=20")
    ).json();
    expect(corrections[0]).toMatchObject({
      reason: editReason,
      severity: "factual",
      to_version: 3,
    });
    const latest = page.locator(".correction").first();
    await expect(latest).toContainText(editReason);
    await expect(latest).toContainText("A fact was wrong");
    await expect(
      latest.getByText("Edited by another owner session.", { exact: true }),
    ).toBeVisible();
    await expect(latest.getByText(edited, { exact: true })).toBeVisible();
    await expect(page.locator("main b")).toHaveCount(0);
    await screenshots("owner-console-scorecard");

    // The fixture uses a real composition without a timed baseline and a legacy approval
    // with no original version history. No network response is replaced for this check.
    expect(report.time_saved_minutes).toBeNull();
    await expect(
      page.getByText("Needs your timed baseline per task", { exact: true }),
    ).toBeVisible();
    await expect(
      page
        .locator(".stat-card")
        .filter({ hasText: "Time saved" })
        .getByText("Not measured yet", { exact: true }),
    ).toBeVisible();
    const unknown = report.decision_types.find(
      (row: { role: string; decision_type: string }) =>
        row.role === state.legacy_unknown.actor &&
        row.decision_type === state.legacy_unknown.decision_type,
    );
    expect(unknown.approved_unknown).toBeGreaterThan(0);
    expect(unknown.error_free_rate).toBeNull();
    await expect(
      page.getByText("Not measured: history unknown", { exact: true }),
    ).toBeVisible();
    for (const row of report.decision_types) {
      expect(row.approval_without_edit_rate).toBeCloseTo(
        row.approved_unchanged / row.proposals,
      );
      if (row.approved_unknown > 0) expect(row.error_free_rate).toBeNull();
      else {
        const approved =
          row.approved_unchanged +
          row.approved_cosmetic +
          row.approved_with_errors;
        expect(row.error_free_rate).toBe(
          approved
            ? (row.approved_unchanged + row.approved_cosmetic) / approved
            : null,
        );
      }
    }
    await expect(
      page.getByText(/unchanged approvals ÷ all proposals/),
    ).toBeVisible();
    await page.screenshot({
      path: "test-results/owner-console-scorecard-unmeasured.png",
      fullPage: true,
    });
  });

  await test.step("owner corrections become immutable proposals accepted for testing without deployment", async () => {
    const protectedBefore = state.training_protected_files.map((file) =>
      fs.readFileSync(file, "utf8"),
    );
    const approvalsBefore = await (
      await page.request.get("/v1/approvals")
    ).json();
    const autonomyBefore = await (
      await page.request.get("/v1/audit?kind=autonomy&limit=1000")
    ).json();
    const entries = (await (
      await page.request.get("/v1/training/corrections")
    ).json()) as TrainingCorrection[];
    const entry = entries.find(
      (item) =>
        item.correction.op_id === state.operations.stale.id &&
        item.correction.reason === editReason,
    );
    expect(entry).toBeDefined();
    expect(entry!.snapshots.length).toBeGreaterThan(0);
    const snapshot = entry!.snapshots[0];
    const rule =
      "Use the corrected date <img src=x onerror=alert(1)> and verify it before replying.";
    const expectedOutput = { ...snapshot.output, body: edited };
    const payload = {
      rule,
      snapshot_id: snapshot.id,
      expected_output: expectedOutput,
    };
    await page.goto("/training");
    await expect(
      page.getByRole("heading", { name: "Training", exact: true }),
    ).toBeVisible();
    await page.getByRole("link", { name: editReason, exact: true }).click();
    await expect(
      page.getByRole("heading", { name: "New training proposal" }),
    ).toBeVisible();
    await page.getByLabel("Proposed rule", { exact: true }).fill(rule);
    await page.getByLabel("Recorded source draft").selectOption(snapshot.id);
    await page.getByLabel("Expected result (JSON)").fill("[]");
    await page
      .getByRole("button", { name: "Create training proposal" })
      .click();
    await expect(
      page
        .getByRole("alert")
        .filter({ hasText: "Enter the expected result as a JSON object." }),
    ).toBeVisible();
    await page
      .getByLabel("Expected result (JSON)")
      .fill(JSON.stringify(expectedOutput, null, 2));
    const creating = page.waitForResponse(
      `**/v1/training/corrections/${entry!.correction.id}/candidates`,
    );
    await page
      .getByRole("button", { name: "Create training proposal" })
      .click();
    const createdResponse = await creating;
    expect(createdResponse.ok()).toBe(true);
    const candidate = (await createdResponse.json()) as TrainingCandidate;
    acceptedTrainingId = candidate.id;
    expect(candidate.status).toBe("proposed");
    expect(candidate.eligible_for_testing).toBe(true);
    expect(candidate.readiness_established).toBe(false);
    await expect(page).toHaveURL(new RegExp(`/training/${candidate.id}$`));
    await expect(page.getByText(rule, { exact: true })).toBeVisible();
    await expect(page.getByText(/Recorded on .* by you\./)).toBeVisible();
    await expect(page.locator("main img")).toHaveCount(0);
    await expect(page.locator("main b")).toHaveCount(0);
    const repeated = await page.request.post(
      `/v1/training/corrections/${entry!.correction.id}/candidates`,
      { data: payload, headers: { Origin: origin } },
    );
    expect(repeated.ok()).toBe(true);
    expect((await repeated.json()).id).toBe(candidate.id);
    const conflicting = await page.request.post(
      `/v1/training/corrections/${entry!.correction.id}/candidates`,
      {
        data: { ...payload, rule: "A different proposed rule" },
        headers: { Origin: origin },
      },
    );
    expect(conflicting.status()).toBe(409);
    await screenshots("owner-console-training-proposal");

    await page.getByRole("button", { name: "Pause everything" }).click();
    await page
      .getByRole("dialog", { name: "Pause everything?" })
      .getByRole("button", { name: "Pause everything now" })
      .click();
    await expect(
      page.getByRole("button", { name: "Accept for testing" }),
    ).toBeDisabled();
    const pausedReview = await page.request.post(
      `/v1/training/candidates/${candidate.id}/review`,
      { data: {}, headers: { Origin: origin } },
    );
    expect(pausedReview.status()).toBe(409);
    await banner.getByRole("button", { name: "Resume", exact: true }).click();
    await expect(
      page.getByRole("button", { name: "Accept for testing" }),
    ).toBeEnabled();
    await page
      .getByLabel("Review note")
      .fill("Keep this case for regression testing only.");
    const reviewing = page.waitForResponse(
      `**/v1/training/candidates/${candidate.id}/review`,
    );
    await page.getByRole("button", { name: "Accept for testing" }).click();
    expect((await reviewing).status()).toBe(200);
    await expect(
      page.getByText("Accepted for testing", { exact: true }),
    ).toBeVisible();
    await expect(page.getByRole("status")).toContainText(
      "No instructions have been deployed.",
    );

    await page.goto(
      `/training/corrections/${state.training_legacy_correction_id}`,
    );
    await expect(
      page.getByText("Incomplete provenance", { exact: true }),
    ).toBeVisible();
    await expect(page.getByLabel("Recorded source draft")).toBeDisabled();
    await page
      .getByLabel("Proposed rule", { exact: true })
      .fill("Retain this legacy correction for an owner review.");
    const creatingLegacy = page.waitForResponse(
      `**/v1/training/corrections/${state.training_legacy_correction_id}/candidates`,
    );
    await page
      .getByRole("button", { name: "Create training proposal" })
      .click();
    const legacyCandidate = (await (
      await creatingLegacy
    ).json()) as TrainingCandidate;
    expect(legacyCandidate.eligible_for_testing).toBe(false);
    await expect(page).toHaveURL(
      new RegExp(`/training/${legacyCandidate.id}$`),
    );
    await expect(
      page.getByRole("button", { name: "Accept for testing" }),
    ).toBeDisabled();
    await page.getByRole("button", { name: "Pause everything" }).click();
    await page
      .getByRole("dialog", { name: "Pause everything?" })
      .getByRole("button", { name: "Pause everything now" })
      .click();
    const rejecting = page.waitForResponse(
      `**/v1/training/candidates/${legacyCandidate.id}/reject`,
    );
    await page.getByRole("button", { name: "Reject proposal" }).click();
    expect((await rejecting).status()).toBe(200);
    await expect(page.getByText("Rejected", { exact: true })).toBeVisible();
    await expect(
      page.getByText("No source draft was recorded for this proposal."),
    ).toBeVisible();
    await screenshots("owner-console-training-incomplete");
    await banner.getByRole("button", { name: "Resume", exact: true }).click();
    await expect(banner).toHaveCount(0);

    const saved = (await (
      await page.request.get(`/v1/training/candidates/${candidate.id}`)
    ).json()) as TrainingCandidate;
    expect(saved.status).toBe("accepted_for_testing");
    expect(saved.rule).toBe(rule);
    expect(saved.expected_output).toEqual(expectedOutput);
    expect(saved.readiness_established).toBe(false);
    expect(saved.regression_case?.owner_reviewed).toBe(false);
    expect(await (await page.request.get("/v1/approvals")).json()).toEqual(
      approvalsBefore,
    );
    expect(
      await (
        await page.request.get("/v1/audit?kind=autonomy&limit=1000")
      ).json(),
    ).toEqual(autonomyBefore);
    expect(
      state.training_protected_files.map((file) =>
        fs.readFileSync(file, "utf8"),
      ),
    ).toEqual(protectedBefore);
    expect(sends()).toHaveLength(2);
  });

  await test.step("signing out revokes browser access", async () => {
    const kept = (await context.cookies()).find(
      (cookie) => cookie.name === "biz_session",
    );
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/auth\/login/);
    expect((await page.request.get("/v1/auth/me")).status()).toBe(401);
    // A copy of the cookie no longer works either.
    expect(kept).toBeDefined();
    await context.addCookies([kept!]);
    expect((await page.request.get("/v1/auth/me")).status()).toBe(401);
    await context.clearCookies();
    await page.goto(`/tasks/${state.operations.approve.task_id}`);
    await expect(page).toHaveURL(
      `/auth/login?next=${encodeURIComponent(`/tasks/${state.operations.approve.task_id}`)}`,
    );
  });

  await test.step("a staff sign-in link works once, and only when it is pressed", async () => {
    await page.goto(state.staff.magic_url);
    expect((await page.request.get("/v1/auth/me")).status()).toBe(401);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(
      page.getByRole("heading", { name: "Approvals", exact: true }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/auth\/login/);
    await page.goto(state.staff.magic_url);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(
      page.getByRole("alert").filter({ hasText: "already used" }),
    ).toBeVisible();
  });

  await test.step("a staff member can pause but only the owner can resume", async () => {
    await page.goto(state.staff.invite_url);
    const registration = page.waitForResponse(
      "**/v1/auth/passkey/register/finish",
    );
    await page.getByRole("button", { name: "Create passkey" }).click();
    expect((await registration).status()).toBe(201);
    await page.getByRole("link", { name: "Continue to sign in" }).click();
    await page.getByLabel("Email address").fill(state.staff.email);
    const login = page.waitForResponse("**/v1/auth/passkey/login/finish");
    await page.getByRole("button", { name: "Sign in with passkey" }).click();
    expect((await login).status()).toBe(200);
    const staff = await (await page.request.get("/v1/auth/me")).json();
    expect(staff.role).toBe("staff");
    await expect(
      page.getByRole("link", { name: "Training", exact: true }),
    ).toHaveCount(0);
    await page.goto("/training");
    await expect(
      page.getByRole("heading", { name: "Owner access required" }),
    ).toBeVisible();
    expect((await page.request.get("/v1/training/corrections")).status()).toBe(
      403,
    );
    expect(
      (
        await page.request.post(
          `/v1/training/candidates/${acceptedTrainingId}/review`,
          { data: {}, headers: { Origin: origin } },
        )
      ).status(),
    ).toBe(403);
    await page.getByRole("button", { name: "Pause everything" }).click();
    const dialog = page.getByRole("dialog", { name: "Pause everything?" });
    await dialog
      .getByLabel(/Reason/)
      .fill("A staff member stopped new work for review.");
    await dialog.getByRole("button", { name: "Pause everything now" }).click();
    await expect(banner).toContainText("Everything is paused");
    await expect(banner).toContainText("Only the owner can resume.");
    await expect(
      banner.getByRole("button", { name: "Resume", exact: true }),
    ).toHaveCount(0);
    const forbidden = await page.request.post("/v1/control/resume", {
      headers: { Origin: origin },
    });
    expect(forbidden.status()).toBe(403);
    expect((await (await page.request.get("/v1/control")).json()).paused).toBe(
      true,
    );
    expect(sends()).toHaveLength(2);
  });
});
