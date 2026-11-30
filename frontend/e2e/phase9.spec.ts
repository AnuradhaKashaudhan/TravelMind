import { mkdirSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { z } from "zod";

const screenshotDirectory = path.join(process.cwd(), "e2e-screenshots");
const authResponseSchema = z.object({
  tokens: z.object({ access_token: z.string() }),
});
const tripIdSchema = z.object({ id: z.string() });
const replanResponseSchema = z.object({ run_id: z.string() });

function trackConsoleErrors(page: Page, errors: string[]): void {
  const sanitize = (message: string): string =>
    message.replace(/([?&]access_token=)[^&\s]+/gi, "$1[redacted]");
  page.on("console", (message) => {
    if (message.type() === "error") {
      errors.push(`${new URL(page.url()).pathname}: ${sanitize(message.text())}`);
    }
  });
  page.on("pageerror", (error) => {
    errors.push(`${new URL(page.url()).pathname}: ${sanitize(error.message)}`);
  });
}

async function saveScreenshot(page: Page, name: string): Promise<void> {
  mkdirSync(screenshotDirectory, { recursive: true });
  await page.screenshot({ path: path.join(screenshotDirectory, name), fullPage: true });
}

test("full fake-provider trip planning and version lifecycle", async ({ page, context }) => {
  test.setTimeout(600_000);
  const consoleErrors: string[] = [];
  trackConsoleErrors(page, consoleErrors);
  context.on("page", (openedPage) => trackConsoleErrors(openedPage, consoleErrors));
  await context.route("https://*.tile.openstreetmap.org/**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "image/gif",
      body: Buffer.from("R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=", "base64"),
    }),
  );
  const email = `phase9-${Date.now()}@example.com`;
  const password = "TravelMind-Test-2026!";
  let accessToken = "";

  await test.step("register a user", async () => {
    await page.goto("/register");
    await page.getByLabel("Full name").fill("Phase Nine Traveler");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    const registration = page.waitForResponse(
      (response) => response.url().endsWith("/api/v1/auth/register"),
      { timeout: 30_000 },
    );
    await page.getByRole("button", { name: "Create account" }).click();
    const registrationResponse = await registration;
    expect(registrationResponse.status()).toBe(201);
    accessToken = authResponseSchema.parse(await registrationResponse.json()).tokens.access_token;
    await expect(page).toHaveURL(/\/trips$/, { timeout: 30_000 });
    await saveScreenshot(page, "01-register.png");
    console.log("PASS E2E: register");
  });

  let tripId = "";
  let runId = "";
  await test.step("create a trip and start planning", async () => {
    await page.goto("/trips/new");
    await page.getByLabel("What would you love to do?").fill("A relaxed trip with local food, art, and a little outdoor time.");
    await page.getByLabel("Trip name").fill("Manali long weekend");
    await page.getByLabel("Destination").fill("Manali");
    await page.getByLabel("Starting from").fill("Delhi, India");
    await page.getByLabel("Travelers").fill("2");
    await page.getByLabel("Start date").fill("2027-01-10");
    await page.getByLabel("End date").fill("2027-01-12");
    await page.getByLabel("Total budget").fill("1200");
    const tripCreation = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        new URL(response.url()).pathname === "/api/v1/trips",
      { timeout: 30_000 },
    );
    const planStart = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        new URL(response.url()).pathname.endsWith("/plan"),
      { timeout: 30_000 },
    );
    await page.getByRole("button", { name: "Create and plan" }).click();
    expect((await tripCreation).status()).toBe(201);
    expect((await planStart).status()).toBe(202);
    await expect(page).toHaveURL(/\/trips\/[^/]+\/live\?run=/, { timeout: 120_000 });
    const match = page.url().match(/\/trips\/([^/]+)\/live/);
    expect(match?.[1]).toBeTruthy();
    tripId = match?.[1] ?? "";
    runId = new URL(page.url()).searchParams.get("run") ?? "";
    expect(runId).toBeTruthy();
    await saveScreenshot(page, "02-create-plan-started.png");
    console.log("PASS E2E: create trip and start plan");
  });

  await test.step("watch the run reach a terminal event", async () => {
    await expect(page.getByText(/run_completed|run_failed/)).toBeVisible({ timeout: 180_000 });
    await expect(page.getByText(/run_completed/)).toBeVisible();
    await expect(page.getByText(/Duration \d+(?:\.\d+)? s/).first()).toBeVisible();
    await saveScreenshot(page, "03-live-run-completed.png");
    console.log("PASS E2E: live run completed");
  });

  await test.step("visit every tab for the completed trip", async () => {
    const completedTabs = [
      { name: "overview", path: `/trips/${tripId}`, ready: () => page.getByText("Plan snapshot") },
      { name: "live", path: `/trips/${tripId}/live?run=${runId}`, ready: () => page.getByText("Workflow progress") },
      { name: "itinerary", path: `/trips/${tripId}/itinerary`, ready: () => page.getByRole("heading", { name: /Day 1/ }) },
      { name: "map", path: `/trips/${tripId}/map`, ready: () => page.locator(".leaflet-container") },
      { name: "budget", path: `/trips/${tripId}/budget`, ready: () => page.getByRole("heading", { name: "Allocated vs estimated" }) },
      { name: "versions", path: `/trips/${tripId}/versions`, ready: () => page.getByRole("heading", { name: "Version history" }) },
      { name: "approvals", path: `/trips/${tripId}/approvals`, ready: () => page.getByText(/No pending approvals|Review this request/) },
      { name: "share", path: `/trips/${tripId}/share`, ready: () => page.getByRole("heading", { name: "Collaborators" }) },
    ];

    for (const [index, tab] of completedTabs.entries()) {
      await page.goto(tab.path);
      await expect(tab.ready()).toBeVisible({ timeout: 30_000 });
      await expect(page.getByRole("navigation", { name: "Trip workspace" })).toBeVisible();
      await expect(page.getByRole("heading", { name: "We couldn’t load this page" })).toHaveCount(0);
      await saveScreenshot(page, `${String(index + 15).padStart(2, "0")}-completed-${tab.name}.png`);
    }
    console.log("PASS E2E: all workspace tabs for completed trip");
  });

  await test.step("review itinerary days and items", async () => {
    await page.goto(`/trips/${tripId}/itinerary`);
    await expect(page.getByRole("heading", { name: /Day 1/ })).toBeVisible({ timeout: 30_000 });
    await expect(page.locator("ol li").first()).toBeVisible();
    await saveScreenshot(page, "04-itinerary.png");
    console.log("PASS E2E: itinerary");
  });

  await test.step("render map markers", async () => {
    await page.goto(`/trips/${tripId}/map`);
    await expect(page.locator(".leaflet-container")).toBeVisible({ timeout: 30_000 });
    await expect(page.locator(".leaflet-marker-icon")).not.toHaveCount(0, { timeout: 30_000 });
    await saveScreenshot(page, "05-map.png");
    console.log("PASS E2E: map markers");
  });

  await test.step("review budget categories", async () => {
    await page.goto(`/trips/${tripId}/budget`);
    await expect(page.getByRole("heading", { name: "Allocated vs estimated" })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("heading", { name: "Estimated category split" })).toBeVisible();
    await expect(page.getByRole("img", { name: "Bar chart comparing allocated and estimated amounts by category" })).toBeVisible();
    await saveScreenshot(page, "06-budget.png");
    console.log("PASS E2E: budget");
  });

  await test.step("reduce budget through preview and confirm", async () => {
    await page.goto(`/trips/${tripId}/itinerary`);
    await expect(page.getByRole("heading", { name: "Refine your plan" })).toBeVisible({ timeout: 30_000 });
    await page.getByRole("button", { name: "Preview changes" }).click();
    await expect(page.getByText("Impact preview")).toBeVisible();
    await saveScreenshot(page, "07-replan-preview.png");
    const replanStarted = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        new URL(response.url()).pathname === `/api/v1/trips/${tripId}/replan`,
      { timeout: 30_000 },
    );
    await page.getByRole("button", { name: "Confirm replan" }).click();
    const response = await replanStarted;
    expect(response.status()).toBe(202);
    const replanRunId = replanResponseSchema.parse(await response.json()).run_id;
    await expect(page).toHaveURL(
      new RegExp(`/trips/${tripId}/live\\?run=${replanRunId}$`),
      { timeout: 30_000 },
    );
    await expect(page.getByText(/replan_completed/)).toBeVisible({ timeout: 180_000 });
    await saveScreenshot(page, "08-replan-completed.png");
    console.log("PASS E2E: budget replan preview and confirm");
  });

  await test.step("compare versions and inspect the diff", async () => {
    await page.goto(`/trips/${tripId}/versions`);
    await expect(page.getByText("Version 2")).toBeVisible({ timeout: 30_000 });
    await page.locator("#from-version").selectOption("1");
    await page.locator("#to-version").selectOption("2");
    await page.getByRole("button", { name: "Compare" }).click();
    await expect(page.getByTestId("version-diff")).toBeVisible();
    await expect(page.getByText(/Total cost delta:/)).toBeVisible();
    await saveScreenshot(page, "09-version-diff.png");
    console.log("PASS E2E: versions and diff");
  });

  await test.step("restore version one as a new version", async () => {
    page.once("dialog", (dialog) => dialog.accept());
    await page.getByRole("button", { name: "Restore" }).last().click();
    await expect(page.getByText(/Version 3/)).toBeVisible({ timeout: 30_000 });
    await saveScreenshot(page, "10-version-restore.png");
    console.log("PASS E2E: restore creates a new version");
  });

  await test.step("load approvals inbox", async () => {
    await page.goto(`/trips/${tripId}/approvals`);
    await expect(page.getByRole("link", { name: "Approvals" })).toBeVisible();
    await expect(page.getByText(/No pending approvals|Review this request/)).toBeVisible({ timeout: 30_000 });
    await saveScreenshot(page, "11-approvals.png");
    console.log("PASS E2E: approvals inbox");
  });

  let sharedUrl = "";
  await test.step("create a read-only share link", async () => {
    await page.goto(`/trips/${tripId}/share`);
    await page.getByRole("button", { name: "Create link" }).click();
    const linkInput = page.getByLabel("Share URL");
    await expect(linkInput).toHaveValue(/\/shared\//, { timeout: 30_000 });
    sharedUrl = await linkInput.inputValue();
    await saveScreenshot(page, "12-share-link.png");
    console.log("PASS E2E: share link");
  });

  await test.step("open shared trip while logged out", async () => {
    const publicPage = await context.newPage();
    await publicPage.goto(sharedUrl);
    await expect(publicPage.getByText("Shared read-only itinerary")).toBeVisible({ timeout: 30_000 });
    await expect(publicPage.getByRole("heading", { name: "Manali long weekend" })).toBeVisible();
    await saveScreenshot(publicPage, "13-public-share.png");
    await publicPage.close();
    console.log("PASS E2E: public read-only share page");
  });

  await test.step("visit every tab for a trip with no completed run", async () => {
    const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
    const response = await page.request.post(`${apiUrl}/api/v1/trips`, {
      headers: { Authorization: `Bearer ${accessToken}` },
      data: {
        title: "Unplanned workspace smoke test",
        destination: "Tokyo",
        traveler_count: 1,
        currency: "USD",
      },
    });
    expect(response.status()).toBe(201);
    const unplannedTripId = tripIdSchema.parse(await response.json()).id;
    const unplannedTabs = [
      { name: "overview", path: `/trips/${unplannedTripId}`, ready: () => page.getByRole("heading", { name: "Ready when you are" }) },
      { name: "live", path: `/trips/${unplannedTripId}/live`, ready: () => page.getByRole("heading", { name: "No active run selected" }) },
      { name: "itinerary", path: `/trips/${unplannedTripId}/itinerary`, ready: () => page.getByText("No itinerary yet. Start planning from the trip overview.") },
      { name: "map", path: `/trips/${unplannedTripId}/map`, ready: () => page.getByText("Plan this trip to see its map.") },
      { name: "budget", path: `/trips/${unplannedTripId}/budget`, ready: () => page.getByText("Plan this trip to see a budget.") },
      { name: "versions", path: `/trips/${unplannedTripId}/versions`, ready: () => page.getByText("Versions appear after the first plan is completed.") },
      { name: "approvals", path: `/trips/${unplannedTripId}/approvals`, ready: () => page.getByText("No pending approvals") },
      { name: "share", path: `/trips/${unplannedTripId}/share`, ready: () => page.getByRole("heading", { name: "Collaborators" }) },
    ];

    for (const [index, tab] of unplannedTabs.entries()) {
      await page.goto(tab.path);
      await expect(tab.ready()).toBeVisible({ timeout: 30_000 });
      await expect(page.getByRole("navigation", { name: "Trip workspace" })).toBeVisible();
      await expect(page.getByRole("heading", { name: "We couldn’t load this page" })).toHaveCount(0);
      if (tab.name === "live") {
        await expect(page.getByText("No runs have been started yet.")).toBeVisible();
      }
      await saveScreenshot(page, `${String(index + 23).padStart(2, "0")}-unplanned-${tab.name}.png`);
    }
    console.log("PASS E2E: all workspace tabs for trip with no completed run");
  });

  await test.step("log out and return to login", async () => {
    await page.getByRole("button", { name: "Log out" }).click();
    await expect(page).toHaveURL(/\/login$/, { timeout: 15_000 });
    await saveScreenshot(page, "14-logout.png");
    console.log("PASS E2E: logout");
  });

  expect(consoleErrors, `Unexpected browser console errors:\n${consoleErrors.join("\n")}`).toEqual([]);
  console.log("PASS E2E: no browser console errors");
});
