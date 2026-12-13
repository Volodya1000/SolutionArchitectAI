// Run from the repository root against the isolated production Compose application.
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { chromium, expect } = require(
  path.resolve("frontend/node_modules/@playwright/test"),
);

const label = process.argv[2];
const action = process.argv[3] || "run";
assert(["A1", "B", "C", "A2"].includes(label));
assert(["run", "inspect", "gallery"].includes(action));
const root = process.cwd();
const evidence = path.join(__dirname);
const protocolPath = path.join(evidence, `protocol-${label}.json`);
assert(
  action !== "run" || !fs.existsSync(protocolPath),
  "Use a fresh evidence directory; preserve every existing attempt",
);
const frozen = JSON.parse(fs.readFileSync(path.join(evidence, "freeze.json")));
const input = frozen.inputs[label.startsWith("A") ? "A" : label];
const origin = process.env.P01_UI_ORIGIN || "http://127.0.0.1:18080";
const now = () => new Date().toISOString();
const record =
  action === "run"
    ? {
        label,
        startedAt: now(),
        applicationSha: frozen.application_sha,
        profileDigest: frozen.profile_digest,
        automated: true,
        humanAcceptance: false,
        input,
        events: [],
      }
    : JSON.parse(fs.readFileSync(protocolPath));

function save(stage, data = {}) {
  record.events.push({ stage, at: now(), ...data });
  fs.writeFileSync(protocolPath, JSON.stringify(record, null, 2) + "\n");
  console.log(JSON.stringify({ label, stage, ...data }));
}
async function read(page, url) {
  const response = await page.request.get(url);
  assert(response.ok(), `GET ${url}: ${response.status()}`);
  return response.json();
}
async function screenshot(page, suffix) {
  await page.screenshot({
    path: path.join(evidence, `${label}-${suffix}.png`),
  });
}
async function visibleResult(page) {
  const statuses = {
    failed: "Извлечение завершилось ошибкой",
    waiting_input: "Ожидает ответа архитектора",
    completed: "Извлечение завершено",
    cancelled: "Извлечение отменено",
  };
  if (["waiting_input", "completed"].includes(record.run.status)) {
    await expect(
      page.locator("summary").filter({ hasText: statuses[record.run.status] }),
    ).toBeVisible();
  } else {
    await expect(
      page.getByRole("region", { name: "Состояние извлечения" }),
    ).toContainText(statuses[record.run.status]);
  }
  if (record.firstRequirement && !record.firstRequirementUiSeconds) {
    await expect(
      page.locator(`#requirement-${record.firstRequirement.id}`),
    ).toBeVisible();
    record.firstRequirementUiSeconds =
      (Date.now() - Date.parse(record.analysisStartedAt)) / 1000;
    record.uiTimeObservedOnLaterInspection = action !== "run";
    save("first-verifiable-requirement-ui-upper-bound", {
      seconds: record.firstRequirementUiSeconds,
      laterInspection: action !== "run",
    });
  }
}
async function settle(page, started) {
  let last = "";
  while (Date.now() - started < 1860000) {
    const run = await read(
      page,
      `${record.taskApi}/extractions/${record.runId}`,
    );
    const first = run.requirements.find((item) =>
      item.sources.some((source) => {
        const fragment = record.parsed.fragments.find(
          (item) => item.fragment_id === source.fragment_id,
        );
        return (
          source.status === "verified" &&
          source.version_id === record.version.version_id &&
          source.sha256 === input.sha256 &&
          fragment?.text.includes(source.quote)
        );
      }),
    );
    if (first && !record.firstRequirementApiSeconds) {
      record.firstRequirementApiSeconds = (Date.now() - started) / 1000;
      record.firstRequirement = first;
      save("first-verifiable-requirement-api", {
        seconds: record.firstRequirementApiSeconds,
      });
    }
    if (
      record.firstRequirement &&
      !record.firstRequirementUiSeconds &&
      (await page
        .locator(`#requirement-${record.firstRequirement.id}`)
        .isVisible())
    ) {
      record.firstRequirementUiSeconds = (Date.now() - started) / 1000;
      await screenshot(page, "first-result");
      save("first-verifiable-requirement-ui", {
        seconds: record.firstRequirementUiSeconds,
      });
    }
    const progress = JSON.stringify([
      run.status,
      run.progress.completed_parts,
      run.requests,
      run.error_code,
    ]);
    if (last !== progress) {
      save("progress", {
        status: run.status,
        parts: run.progress.completed_parts,
        requests: run.requests,
        error: run.error_code,
      });
      last = progress;
    }
    if (
      ["waiting_input", "completed", "failed", "cancelled"].includes(run.status)
    )
      return run;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error("Measurement exceeded the configured operation deadline");
}

(async () => {
  const browser = await chromium.launch({
    executablePath:
      process.env.PLAYWRIGHT_EXECUTABLE_PATH || "/usr/bin/chromium",
    headless: true,
  });
  const context = await browser.newContext({
    baseURL: origin,
    viewport: { width: 1440, height: 900 },
    colorScheme: "light",
  });
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  record.browser = browser.version();
  try {
    if (action === "run") {
      record.entryAt = now();
      await page.goto("/");
      await page
        .getByRole("combobox", { name: "Тема", exact: true })
        .selectOption("light");
      await expect(
        page.getByRole("button", { name: /^Выбрать проект и задачу:/ }),
      ).toBeVisible();
      record.connection = await read(page, "/api/model/connection");
      assert.equal(record.connection.model, frozen.profile.model);
      assert.equal(record.connection.structured_mode, "json_text");
      await screenshot(page, "entry");
      await page
        .getByRole("button", { name: /^Выбрать проект и задачу:/ })
        .click();
      await page
        .getByRole("button", { name: "Новая задача", exact: true })
        .click();
      await page
        .getByRole("textbox", { name: "Название задачи" })
        .fill(`P01 ${label} — независимый проход по исходному документу`);
      await page
        .getByRole("button", { name: "Создать задачу", exact: true })
        .click();
      await expect(page).toHaveURL(/\/tasks\/[0-9a-f-]+$/);
      record.taskCreatedAt = now();
      record.taskPath = new URL(page.url()).pathname;
      record.taskApi = "/api" + record.taskPath;
      assert.deepEqual(await read(page, `${record.taskApi}/documents`), []);
      assert.deepEqual(await read(page, `${record.taskApi}/extractions`), []);
      const bytes = fs.readFileSync(path.join(root, input.path));
      assert.equal(
        crypto.createHash("sha256").update(bytes).digest("hex"),
        input.sha256,
      );
      save("independent-empty-task-created", { task: record.taskPath });
      await page.getByRole("link", { name: "Документы", exact: true }).click();
      await page
        .getByLabel("Новый документ", { exact: true })
        .setInputFiles(path.join(root, input.path));
      await page
        .getByRole("button", { name: "Загрузить документ", exact: true })
        .click();
      await expect(
        page.getByText(
          "Версия сохранена. Ранее загруженные версии доступны в истории.",
        ),
      ).toBeVisible();
      const documents = await read(page, `${record.taskApi}/documents`);
      assert.equal(documents.length, 1);
      record.version = documents[0].latest_version;
      assert.equal(record.version.sha256, input.sha256);
      record.parsed = await read(
        page,
        `${record.taskApi}/document-versions/${record.version.version_id}/parsed`,
      );
      await screenshot(page, "loaded");
      await page
        .getByRole("checkbox", {
          name: `Выбрать последнюю версию ${path.basename(input.path)}`,
          exact: true,
        })
        .check();
      const response = page.waitForResponse(
        (response) =>
          response.url().endsWith(`${record.taskApi}/extractions`) &&
          response.request().method() === "POST",
      );
      const started = Date.now();
      record.analysisStartedAt = now();
      await page
        .getByRole("button", { name: "Извлечь требования", exact: true })
        .click();
      const accepted = await response;
      assert.equal(accepted.status(), 202);
      record.runId = (await accepted.json()).id;
      save("analysis-started", {
        run: record.runId,
        fragments: record.parsed.fragments.length,
      });
      record.run = await settle(page, started);
      record.terminalSeconds = (Date.now() - started) / 1000;
      record.clarifications = await read(
        page,
        `${record.taskApi}/extractions/${record.runId}/clarifications`,
      );
      record.retry = await read(
        page,
        `${record.taskApi}/extractions/${record.runId}/retry`,
      );
      await visibleResult(page);
      await screenshot(page, "terminal");
      record.visibleTerminalText = await page.locator("main").innerText();
      save("first-terminal-state", {
        status: record.run.status,
        seconds: record.terminalSeconds,
        requirements: record.run.requirements.length,
        questions: record.clarifications.questions.length,
      });
    } else {
      await page.goto(`${record.taskPath}/requirements?run=${record.runId}`);
    }
    const current = await read(
      page,
      `${record.taskApi}/extractions/${record.runId}`,
    );
    assert.deepEqual(current, record.run);
    assert.deepEqual(
      await read(
        page,
        `${record.taskApi}/document-versions/${record.version.version_id}/parsed`,
      ),
      record.parsed,
    );
    await page.reload();
    assert.deepEqual(
      await read(page, `${record.taskApi}/extractions/${record.runId}`),
      record.run,
    );
    await visibleResult(page);
    await screenshot(
      page,
      action === "run"
        ? "reload"
        : process.env.P01_AFTER_RESTART === "1"
          ? "restart"
          : "inspected",
    );
    save("durable-readback", {
      reload: true,
      afterProcessRestart: process.env.P01_AFTER_RESTART === "1",
      status: current.status,
      requirements: current.requirements.length,
      requests: current.requests,
    });
    if (action === "gallery") {
      record.gallery = [];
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
          assert(
            (await page.evaluate(() => document.documentElement.scrollWidth)) <=
              width,
          );
          await screenshot(page, `${width}-${theme}`);
          record.gallery.push({
            width,
            height,
            theme,
            horizontalPageOverflow: false,
          });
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
      record.systemThemeVerified = true;
      await page.setViewportSize({ width: 1440, height: 900 });
      await page
        .getByRole("combobox", { name: "Тема", exact: true })
        .selectOption("light");
      save("gallery-and-theme-verified");
    }
  } catch (error) {
    save("measurement-error", { message: error.message });
    await screenshot(page, "measurement-error");
    throw error;
  } finally {
    await context.close();
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
