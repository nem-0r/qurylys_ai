import { test, expect } from "@playwright/test";
import { dictionaries } from "../src/lib/locale-store";

test("responsive project pages retain the selected project after reload", async ({ page }, info) => {
  const response = await page.request.get("/api/v1/projects?limit=50");
  expect(response.ok()).toBe(true);
  const projects = (await response.json()).items as { id: string; name: string }[];
  // Use a persisted older project to catch silent fallback to the newest one.
  const project = projects.at(-1);
  expect(project, "The workflow fixture or an existing synthetic project is required").toBeDefined();
  await page.goto("/projects");
  await page.evaluate((id) => localStorage.setItem("qurylys-project", id), project!.id);
  await page.setViewportSize({ width: 390, height: 844 });
  for (const locale of ["ru", "kk"]) for (const theme of ["light", "dark"]) {
    await page.evaluate(({ locale, theme }) => {
      localStorage.setItem("qurylys-locale", locale);
      localStorage.setItem("qurylys-theme", theme);
    }, { locale, theme });
    for (const route of ["/", "/projects", `/projects/${project!.id}`]) {
      await page.goto(route);
      await expect(page.locator("main h1")).toBeVisible();
      const dictionary = dictionaries[locale as "ru" | "kk"];
      const title = route === "/" ? dictionary.nav.dashboard : route === "/projects" ? dictionary.nav.projects : dictionary.projects.workspace;
      await expect(page).toHaveTitle(`${title} · Qurylys AI`);
      expect(await page.locator("input:not([id]):not([name]), select:not([id]):not([name]), textarea:not([id]):not([name])").count()).toBe(0);
      await expect(page.locator(".project-select select")).toHaveValue(project!.id);
      if (route === "/projects") {
        await expect(page.locator("tbody tr").first()).toBeVisible();
        // Exercise a long unbroken name without writing another server fixture.
        await page.locator("a.project-name strong").first().evaluate((node) => { node.textContent = "Синтетический".repeat(10); });
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
      await info.attach(`${locale}-${theme}-${route === "/" ? "dashboard" : route === "/projects" ? "projects" : "workspace"}`, { body: await page.screenshot(), contentType: "image/png" });
    }
  }
  const icon = await page.request.get("/favicon.ico");
  expect(icon.ok()).toBe(true);
  expect(icon.headers()["content-type"]).toContain("image/svg+xml");
  const projectsHtml = await page.request.get("/projects");
  expect(await projectsHtml.text()).toContain("<title>Проекты · Qurylys AI</title>");
  await page.locator(".mobile-menu").click();
  const settings = page.locator('aside a[href="/settings"]');
  await expect(settings).toBeInViewport();
  expect(await page.locator(".sidebar").evaluate((node) => node.getBoundingClientRect().bottom)).toBeLessThanOrEqual(844);
  await settings.click();
  await expect(page).toHaveURL("/settings");
  await expect(page).toHaveTitle(`${dictionaries.kk.settings.title} · Qurylys AI`);
});
