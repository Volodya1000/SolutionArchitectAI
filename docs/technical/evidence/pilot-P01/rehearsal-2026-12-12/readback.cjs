// Read-only task/source checks; optional gallery changes only the saved theme preference.
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { chromium, expect } = require(
  path.resolve("frontend/node_modules/@playwright/test"),
);
const AxeBuilder = require(
  path.resolve("frontend/node_modules/@axe-core/playwright"),
).default;
const origin = process.env.P01_UI_ORIGIN || "http://127.0.0.1:18080";
const stage = process.argv[2];
assert(["before-restart", "after-restart"].includes(stage));
const labels = ["A1", "B", "C", "A2"];
const cases = labels.map((label) => {
  const run = JSON.parse(
    fs.readFileSync(path.join(__dirname, `protocol-${label}.json`)),
  );
  const file = path.join(__dirname, `continuation-${label}.json`);
  const continuation = fs.existsSync(file)
    ? JSON.parse(fs.readFileSync(file))
    : null;
  return {
    label,
    run,
    expectedRun: continuation?.afterRun || run.run,
    expectedView:
      continuation?.afterResume ||
      continuation?.afterAnswers ||
      run.clarifications,
  };
});
const report = {
  stage,
  startedAt: new Date().toISOString(),
  tasks: [],
  automated: true,
  humanAcceptance: false,
};
const reportPath = path.join(__dirname, `readback-${stage}.json`);
if (fs.existsSync(reportPath)) {
  let attempt = 1;
  while (
    fs.existsSync(
      path.join(__dirname, `readback-${stage}-attempt-${attempt}.json`),
    )
  )
    attempt++;
  fs.copyFileSync(
    reportPath,
    path.join(__dirname, `readback-${stage}-attempt-${attempt}.json`),
  );
}
function save() {
  fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + "\n");
}
async function read(page, url) {
  const response = await page.request.get(url);
  assert(response.ok(), `${url}: ${response.status()}`);
  return response.json();
}
(async () => {
  const browser = await chromium.launch({
    executablePath:
      process.env.PLAYWRIGHT_EXECUTABLE_PATH || "/usr/bin/chromium",
    headless: true,
  });
  report.browser = browser.version();
  try {
    for (const test of cases) {
      const context = await browser.newContext({
        baseURL: origin,
        viewport: { width: 1440, height: 900 },
        colorScheme: "light",
      });
      const page = await context.newPage();
      const record = {
        label: test.label,
        task: test.run.taskPath,
        scopeChecks: [],
      };
      report.tasks.push(record);
      save();
      try {
        const extraction = `${test.run.taskApi}/extractions/${test.run.runId}`;
        assert.deepEqual(await read(page, extraction), test.expectedRun);
        assert.deepEqual(
          await read(page, `${extraction}/clarifications`),
          test.expectedView,
        );
        assert.deepEqual(
          await read(
            page,
            `${test.run.taskApi}/document-versions/${test.run.version.version_id}/parsed`,
          ),
          test.run.parsed,
        );
        const original = await page.request.get(
          `${test.run.taskApi}/document-versions/${test.run.version.version_id}/content`,
        );
        assert(original.ok());
        record.originalSha256 = crypto
          .createHash("sha256")
          .update(await original.body())
          .digest("hex");
        assert.equal(record.originalSha256, test.run.input.sha256);
        record.requirements = test.expectedRun.requirements.map(
          (item) => item.id,
        );
        record.questions = test.expectedView.questions.map((item) => ({
          id: item.id,
          status: item.status,
          revision: item.revision,
        }));
        record.decisions = test.expectedView.decisions.map(
          (item) => item.decision_id,
        );
        record.requests = test.expectedRun.requests;
        record.status = test.expectedRun.status;
        for (const foreign of cases.filter(
          (item) => item.label !== test.label,
        )) {
          for (const suffix of [
            `extractions/${foreign.run.runId}`,
            `document-versions/${foreign.run.version.version_id}/parsed`,
          ]) {
            const response = await page.request.get(
              `${test.run.taskApi}/${suffix}`,
            );
            assert.equal(response.status(), 404);
            record.scopeChecks.push({
              foreign: foreign.label,
              resource: suffix,
              status: response.status(),
            });
          }
        }
        await page.goto(
          `${test.run.taskPath}/requirements?run=${test.run.runId}`,
        );
        const first = test.expectedView.requirements.find(
          (item) => item.id === test.run.firstRequirement.id,
        );
        const source = first.sources.find(
          (source) => source.status === "verified",
        );
        const row = page.locator(`#requirement-${first.id}`);
        await expect(row).toBeVisible();
        await expect(
          page.getByRole("tab", {
            name: `Уточнения ${test.expectedView.questions.length}`,
            exact: true,
          }),
        ).toBeVisible();
        await page.screenshot({
          path: path.join(__dirname, `${test.label}-${stage}.png`),
        });
        await page.reload();
        await expect(row).toBeVisible();
        await expect(
          page.getByRole("tab", {
            name: `Уточнения ${test.expectedView.questions.length}`,
            exact: true,
          }),
        ).toBeVisible();
        assert.deepEqual(await read(page, extraction), test.expectedRun);
        assert.deepEqual(
          await read(page, `${extraction}/clarifications`),
          test.expectedView,
        );
        const link = row.getByRole("link", { name: /^Источник/ }).first();
        const target = await link.getAttribute("href");
        let tabs = 0;
        while (
          tabs < 250 &&
          (await page.evaluate(() =>
            document.activeElement?.getAttribute("href"),
          )) !== target
        ) {
          await page.keyboard.press("Tab");
          tabs++;
        }
        assert(tabs < 250, "Source not reachable by Tab");
        record.keyboard = { tabsToSource: tabs, target, action: "Enter" };
        await page.keyboard.press("Enter");
        const fragment = page.locator(`#source-fragment-${source.fragment_id}`);
        await expect(fragment).toBeVisible();
        await expect(fragment).toContainText(source.quote);
        const query = new URL(page.url()).searchParams;
        assert.equal(query.get("version"), test.run.version.version_id);
        record.citation = {
          source,
          exactInOriginalParsedFragment: test.run.parsed.fragments
            .find((item) => item.fragment_id === source.fragment_id)
            .text.includes(source.quote),
        };
        assert(record.citation.exactInOriginalParsedFragment);
        await page.screenshot({
          path: path.join(__dirname, `${test.label}-source-${stage}.png`),
        });
        await page.keyboard.press("Alt+ArrowLeft");
        record.keyboard.altLeftNavigated = !new URL(
          page.url(),
        ).pathname.endsWith("/documents");
        if (!record.keyboard.altLeftNavigated) {
          const backTarget = await page
            .getByRole("link", { name: "Требования", exact: true })
            .getAttribute("href");
          let returnTabs = 0;
          while (
            returnTabs < 250 &&
            (await page.evaluate(() =>
              document.activeElement?.getAttribute("href"),
            )) !== backTarget
          ) {
            await page.keyboard.press("Shift+Tab");
            returnTabs++;
          }
          assert(
            returnTabs < 250,
            "Requirements navigation not reachable by Shift+Tab",
          );
          await page.keyboard.press("Enter");
          record.keyboard.returnAction = `Shift+Tab × ${returnTabs}, Требования, Enter`;
        } else record.keyboard.returnAction = "Alt+ArrowLeft";
        await expect(row).toBeVisible();
        record.keyboard.focusAfterReturn = await page.evaluate(() => ({
          tag: document.activeElement?.tagName,
          href: document.activeElement?.getAttribute("href"),
        }));
        record.keyboard.focusRestored =
          record.keyboard.focusAfterReturn.href === target;
        if (test.label === "B") {
          const wrong = test.expectedView.questions.find((item) =>
            item.gap_key.endsWith(":booking_conflict_resolution_mechanism"),
          );
          const requirement = test.expectedView.requirements.find(
            (item) => item.id === wrong.requirement_ids[0],
          );
          await page.goto(
            `${test.run.taskPath}/requirements?run=${test.run.runId}&requirement=${requirement.id}`,
          );
          await expect(
            page.locator(`#requirement-${requirement.id}`),
          ).toContainText("Дополнительный приоритет победителя");
          record.mismatchedQuestion = {
            id: wrong.id,
            text: wrong.text,
            requirementId: requirement.id,
            requirementText: requirement.normalized_text,
          };
          await page.screenshot({
            path: path.join(__dirname, `B-wrong-binding-${stage}.png`),
          });
        }
        record.readbackPassed = true;
        save();
      } finally {
        await context.close();
      }
    }
    if (stage === "after-restart") {
      const test = cases[0];
      const context = await browser.newContext({ baseURL: origin });
      const page = await context.newPage();
      report.gallery = [];
      await page.goto(
        `${test.run.taskPath}/requirements?run=${test.run.runId}`,
      );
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
          await expect(page.locator("html")).toHaveClass(
            theme === "dark" ? /dark/ : /^(?!.*dark)/,
          );
          const overflow = await page.evaluate(
            () => document.documentElement.scrollWidth > innerWidth,
          );
          assert(!overflow);
          const axe = await new AxeBuilder({ page })
            .include("#conversation")
            .analyze();
          report.gallery.push({
            width,
            height,
            theme,
            horizontalPageOverflow: overflow,
            axeViolations: axe.violations.map((item) => ({
              id: item.id,
              impact: item.impact,
              nodes: item.nodes.length,
            })),
            axeIncomplete: axe.incomplete.map((item) => item.id),
          });
          await page.screenshot({
            path: path.join(__dirname, `A1-${width}-${theme}.png`),
          });
          save();
        }
      }
      await page.reload();
      await expect(
        page.getByRole("combobox", { name: "Тема", exact: true }),
      ).toHaveValue("dark");
      await page
        .getByRole("combobox", { name: "Тема", exact: true })
        .selectOption("system");
      await page.emulateMedia({ colorScheme: "dark" });
      await expect(page.locator("html")).toHaveClass(/dark/);
      await page.emulateMedia({ colorScheme: "light" });
      await expect(page.locator("html")).not.toHaveClass(/dark/);
      report.systemThemeAndPersistence = true;
      await page
        .getByRole("combobox", { name: "Тема", exact: true })
        .selectOption("light");
      await context.close();
    }
    report.completedAt = new Date().toISOString();
    save();
    console.log(
      JSON.stringify({
        stage,
        tasks: report.tasks.map((item) => ({
          label: item.label,
          status: item.status,
          readback: item.readbackPassed,
          keyboard: item.keyboard,
        })),
      }),
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  report.error = error.message;
  save();
  console.error(error);
  process.exitCode = 1;
});
