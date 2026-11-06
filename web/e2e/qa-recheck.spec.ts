import { test, expect } from "@playwright/test";
import { dictionaries } from "../src/lib/locale-store";

test("QA recheck: labelled fields, mobile cards and Kazakh async review progress", async ({ page }, info) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  const response = await page.request.get("/api/v1/projects?limit=50");
  expect(response.ok()).toBe(true);
  const project = ((await response.json()).items as { id: string }[])[0];
  expect(project).toBeDefined();
  await page.goto("/projects");
  await page.evaluate((id) => {
    localStorage.setItem("qurylys-project", id);
    localStorage.setItem("qurylys-locale", "kk");
  }, project.id);
  await page.setViewportSize({ width: 390, height: 844 });
  for (const route of ["/projects", "/research", "/reviews", "/assistant", `/projects/${project.id}`]) {
    await page.goto(route);
    await expect(page.locator("html")).toHaveAttribute("lang", "kk");
    await expect(page.locator("main h1")).toBeVisible();
    await expect(page.locator("input:not([id]):not([name]), select:not([id]):not([name]), textarea:not([id]):not([name])")).toHaveCount(0);
    const unlabelled = await page.locator("main input:not([hidden]), main select, main textarea").evaluateAll((fields) => fields.filter((field) => {
      const control = field as HTMLInputElement;
      return !control.labels?.length && !control.getAttribute("aria-label") && !control.getAttribute("aria-labelledby");
    }).map((field) => field.outerHTML));
    expect(unlabelled).toEqual([]);
    if (route === "/projects") {
      const name = page.locator(".projects-table .project-name strong").first();
      await expect(name).toBeVisible();
      await name.evaluate((node) => { node.textContent = "ДлинноеНазваниеБезПробелов".repeat(8); });
      const bounds = await name.boundingBox();
      expect(bounds!.width).toBeGreaterThan(200);
      expect(bounds!.height).toBeLessThan(80);
      await page.screenshot({ path: info.outputPath("projects-kk-390.png"), fullPage: true });
    }
    if (route.startsWith("/projects/")) {
      await expect(page.locator('input[type="file"]')).toBeHidden();
      await expect(page.locator(".dropzone")).toBeVisible();
      const snapshot = await page.locator(".upload-panel").ariaSnapshot();
      expect(snapshot).not.toContain("Файл не выбран");
      await info.attach("localized-upload-accessibility", { body: snapshot, contentType: "text/plain" });
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  }
  // Display an async checkpoint through the real page without starting model work.
  await page.route("**/api/v1/reviews/qa-mobile-session", (route) => route.fulfill({ json: {
    session_id: "qa-mobile-session", project_id: project.id, status: "starting", pending: null, report: null, history: [], resumable: false,
    progress: { iteration: 0, decisions_made: 0, decisions_applied: 0, open_in_queue: 0, validation_status: null, stage: "run_deterministic_checks" },
  } }));
  await page.goto(`/reviews?project=${project.id}&session=qa-mobile-session`);
  const starting = page.locator(".review-starting");
  await expect(starting).toContainText("Детерминделген тексерулер");
  await expect(starting.getByRole("progressbar")).toBeVisible();
  await expect(starting.getByRole("progressbar")).not.toHaveAttribute("value");
  await expect(page.getByRole("button", { name: dictionaries.kk.reviewSession.start, exact: true })).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: info.outputPath("reviews-starting-kk-390.png"), fullPage: true });
  expect(errors).toEqual([]);
});
