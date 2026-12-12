// Diagnostic for an untouched P01 installation, not a passing product acceptance test.
// Run from the repository root; writes only screenshots, this protocol and theme preference.
import { writeFile } from "node:fs/promises";
import {
  chromium,
  expect,
} from "../../../../frontend/node_modules/@playwright/test/index.mjs";

const baseURL = process.env.SAA_APP_URL;
if (!baseURL)
  throw new Error("Set SAA_APP_URL to the disposable P01 installation");
const output = new URL("./", import.meta.url);
const browser = await chromium.launch({
  ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH
    ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }
    : {}),
});
const protocol = {
  browser: browser.version(),
  baseURL,
  attempts: [],
  layouts: [],
};

async function openPicker(page) {
  if (
    await page.getByRole("button", { name: "Меню", exact: true }).isVisible()
  ) {
    await page.getByRole("button", { name: "Меню", exact: true }).click();
  }
  const trigger = page.getByRole("button", {
    name: /^Выбрать проект и задачу:/,
  });
  await trigger.click();
  const picker = page.getByRole("dialog", {
    name: "Проект и задача",
    exact: true,
  });
  await expect(picker).toContainText("Обсуждение архитектуры");
  await expect(
    picker.getByRole("button", { name: "Новая задача", exact: true }),
  ).toHaveCount(0);
  return picker;
}

try {
  for (const input of ["A", "B", "C"]) {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 900 },
    });
    const page = await context.newPage();
    const started = new Date().toISOString();
    const start = performance.now();
    await page.goto(baseURL);
    await expect(
      page.getByRole("heading", {
        name: "Обсуждение архитектуры",
        exact: true,
      }),
    ).toBeVisible();
    const picker = await openPicker(page);
    const secondsToBlocker = (performance.now() - start) / 1000;
    const projects = await (
      await page.request.get(`${baseURL}/api/projects`)
    ).json();
    expect(projects).toHaveLength(1);
    expect(projects[0].can_create_tasks).toBe(false);
    const tasksURL = `${baseURL}/api/projects/${projects[0].project_id}/tasks`;
    const tasksBefore = await (await page.request.get(tasksURL)).json();
    expect(tasksBefore).toHaveLength(1);
    expect(tasksBefore[0].binding.git_state).toBe("uninitialized");
    await page.screenshot({
      path: new URL(`${input}-blocked.png`, output).pathname,
    });
    const actualText = await picker.innerText();
    await page.keyboard.press("Escape");
    await expect(
      page.getByRole("button", { name: /^Выбрать проект и задачу:/ }),
    ).toBeFocused();
    await page.reload();
    await expect(
      page.getByRole("heading", {
        name: "Обсуждение архитектуры",
        exact: true,
      }),
    ).toBeVisible();
    await openPicker(page);
    const tasksAfter = await (await page.request.get(tasksURL)).json();
    expect(tasksAfter).toEqual(tasksBefore);
    await page.screenshot({
      path: new URL(`${input}-reload.png`, output).pathname,
    });
    protocol.attempts.push({
      input,
      started,
      secondsToBlocker,
      actualText,
      projects,
      tasksBefore,
      tasksAfter,
      uploaded: false,
      modelGenerationRequests: 0,
      retries: 0,
      result:
        "Cannot create an independent empty task; stop before upload. Existing migration task was not reused.",
    });
    await context.close();
  }

  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();
  await page.goto(baseURL);
  await expect(
    page.getByRole("heading", { name: "Обсуждение архитектуры", exact: true }),
  ).toBeVisible();
  const trigger = page.getByRole("button", {
    name: /^Выбрать проект и задачу:/,
  });
  let tabs = 0;
  while (
    !(await trigger.evaluate((node) => node === document.activeElement)) &&
    tabs < 40
  ) {
    await page.keyboard.press("Tab");
    tabs += 1;
  }
  await expect(trigger).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("dialog", { name: "Проект и задача", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  protocol.keyboard = {
    tabsToPicker: tabs,
    enterOpened: true,
    escapeReturnedFocus: true,
  };

  for (const viewport of [
    { width: 1440, height: 900 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(viewport);
    for (const theme of ["light", "dark"]) {
      const preference = await page.request.put(`${baseURL}/api/preferences`, {
        data: { theme },
      });
      expect(preference.ok()).toBe(true);
      await page.reload();
      await expect(
        page.getByRole("heading", {
          name: "Обсуждение архитектуры",
          exact: true,
        }),
      ).toBeVisible();
      const picker = await openPicker(page);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth,
      );
      expect(overflow).toBe(false);
      await expect
        .poll(() =>
          page
            .locator("html")
            .evaluate((node) => node.classList.contains("dark")),
        )
        .toBe(theme === "dark");
      const appliedTheme = theme;
      const file = `blocked-${viewport.width}-${theme}.png`;
      await page.screenshot({ path: new URL(file, output).pathname });
      protocol.layouts.push({
        ...viewport,
        theme,
        appliedTheme,
        overflow,
        file,
        pickerText: await picker.innerText(),
      });
    }
  }
  await page.request.put(`${baseURL}/api/preferences`, {
    data: { theme: "system" },
  });
  await page.emulateMedia({ colorScheme: "dark" });
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  protocol.systemTheme = {
    preference: "system",
    emulatedOS: "dark",
    applied: "dark",
  };
  await context.close();
} finally {
  await writeFile(
    new URL("browser-protocol.json", output),
    JSON.stringify(protocol, null, 2) + "\n",
  );
  await browser.close();
}
