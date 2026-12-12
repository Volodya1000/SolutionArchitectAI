const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium, expect } = require(
  path.resolve("frontend/node_modules/@playwright/test"),
);
(async () => {
  const record = JSON.parse(
    fs.readFileSync(path.join(__dirname, "protocol-A1.json")),
  );
  const browser = await chromium.launch({
    executablePath:
      process.env.PLAYWRIGHT_EXECUTABLE_PATH || "/usr/bin/chromium",
    headless: true,
  });
  const page = await browser.newPage({
    baseURL: process.env.P01_UI_ORIGIN || "http://127.0.0.1:18080",
  });
  const results = [];
  try {
    await page.goto(`${record.taskPath}/requirements?run=${record.runId}`);
    await expect(
      page.getByRole("table", { name: "Кандидаты требований" }),
    ).toBeVisible();
    for (const [width, height] of [
      [1440, 900],
      [390, 844],
    ]) {
      await page.setViewportSize({ width, height });
      for (const theme of ["light", "dark"]) {
        await page
          .getByRole("combobox", { name: "Тема", exact: true })
          .selectOption(theme);
        const samples = await page.evaluate(() => {
          const rgb = (value) => value.match(/[\d.]+/g).map(Number);
          const luminance = (color) =>
            color
              .slice(0, 3)
              .map((x) => {
                const c = x / 255;
                return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
              })
              .reduce((sum, x, i) => sum + x * [0.2126, 0.7152, 0.0722][i], 0);
          return [
            "h1",
            ".error-text",
            ".coverage-warning",
            ".extraction-status .notice",
            ".evidence-list a",
            "button.bg-primary",
          ].flatMap((selector) => {
            const element = document.querySelector(selector);
            if (!element) return [];
            const style = getComputedStyle(element);
            let ancestor = element;
            let background = null;
            while (ancestor) {
              const color = rgb(getComputedStyle(ancestor).backgroundColor);
              if ((color[3] ?? 1) === 1) {
                background = color;
                break;
              }
              ancestor = ancestor.parentElement;
            }
            if (!background)
              return [{ selector, result: "background not resolved" }];
            const foreground = rgb(style.color);
            const a = luminance(foreground);
            const b = luminance(background);
            const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
            const large =
              parseFloat(style.fontSize) >= 24 ||
              (parseFloat(style.fontSize) >= 18.66 &&
                parseFloat(style.fontWeight) >= 700);
            return [
              {
                selector,
                text: element.textContent.trim().slice(0, 90),
                foreground: style.color,
                background: background.slice(0, 3),
                ratio: Math.round(ratio * 100) / 100,
                minimum: large ? 3 : 4.5,
                passes: ratio >= (large ? 3 : 4.5),
              },
            ];
          });
        });
        const button = page.getByRole("button", {
          name: "Продолжить анализ · повтор 1 из 2",
          exact: true,
        });
        await button.scrollIntoViewIfNeeded();
        await expect(button).toBeVisible();
        const bounds = await button.boundingBox();
        assert(
          bounds.x >= 0 &&
            bounds.x + bounds.width <= width &&
            bounds.height > 0,
        );
        results.push({
          width,
          height,
          theme,
          samples,
          recoveryButtonWithinHorizontalViewport: true,
        });
      }
    }
    await page
      .getByRole("combobox", { name: "Тема", exact: true })
      .selectOption("light");
    fs.writeFileSync(
      path.join(__dirname, "contrast.json"),
      JSON.stringify(
        {
          method:
            "WCAG relative luminance of computed opaque CSS colors for sampled actual UI text; not a full-page contrast certification",
          results,
        },
        null,
        2,
      ) + "\n",
    );
    console.log(
      JSON.stringify(
        results.map((x) => ({
          width: x.width,
          theme: x.theme,
          samples: x.samples,
        })),
      ),
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
