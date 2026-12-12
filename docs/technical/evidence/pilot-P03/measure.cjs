const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const assert = require("node:assert/strict");
const root = process.cwd();
const { chromium, expect } = require(
  path.join(root, "frontend/node_modules/@playwright/test"),
);
const mode = process.argv[2];
const input = process.argv[3];
const resume = process.argv[4] === "resume";
const inspect = process.argv[4] === "inspect";
const inspectSource = process.argv[4] === "source";
assert(["real", "controlled", "baseline"].includes(mode));
assert(["A", "C"].includes(input));
const state = path.join(root, ".build/p03", mode);
const evidence = path.join(root, "docs/technical/evidence/pilot-P03");
fs.mkdirSync(evidence, { recursive: true });
const stateFile = path.join(state, `case-${input}.json`);
const profile = {
  A: [
    "docs/technical/evidence/example-live-audit/parts-i-ii.pdf",
    "application/pdf",
  ],
  C: [
    "docs/technical/pilot/inputs/equipment.docx",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  ],
}[input];
const origin =
  process.env.P03_UI_ORIGIN ||
  `http://127.0.0.1:${mode === "real" ? 5173 : mode === "baseline" ? 5176 : 5174}`;
const now = () => new Date().toISOString();
const hashes = (requirements) =>
  requirements.map((value) => ({
    id: value.id,
    sha256: crypto
      .createHash("sha256")
      .update(JSON.stringify(value))
      .digest("hex"),
  }));
function trace() {
  const file = path.join(state, "trace.jsonl");
  return fs.existsSync(file)
    ? fs
        .readFileSync(file, "utf8")
        .trim()
        .split("\n")
        .filter(Boolean)
        .map((line) => JSON.parse(line))
    : [];
}
const record =
  resume || inspect || inspectSource
    ? JSON.parse(fs.readFileSync(stateFile, "utf8"))
    : {
        mode,
        input,
        automated: true,
        humanAcceptance: false,
        startedAt: now(),
        stages: [],
      };
function save(stage, data = {}) {
  record.stages.push({ stage, at: now(), ...data });
  fs.writeFileSync(stateFile, JSON.stringify(record, null, 2));
  console.log(JSON.stringify({ mode, input, stage, ...data }));
}
async function read(page, url) {
  const response = await page.request.get(url);
  assert(response.ok(), `GET ${url}: ${response.status()}`);
  return response.json();
}
async function captures(page, prefix) {
  await expect(
    page.getByRole("table", { name: "Кандидаты требований" }),
  ).toBeVisible();
  for (const [width, height] of [
    [1440, 900],
    [390, 844],
  ])
    for (const theme of ["light", "dark"]) {
      await page.setViewportSize({ width, height });
      await page
        .getByRole("combobox", { name: "Тема", exact: true })
        .selectOption(theme);
      const section = page.getByRole("region", {
        name: "Продолжение незавершённого анализа",
      });
      if (await section.isVisible())
        await section
          .getByRole("heading", { name: "Продолжение анализа", exact: true })
          .evaluate((element) => element.scrollIntoView({ block: "start" }));
      assert(
        (await page.evaluate(() => document.documentElement.scrollWidth)) <=
          width,
      );
      await page.screenshot({
        path: path.join(evidence, `${prefix}-${width}-${theme}.png`),
      });
    }
}
async function terminal(page, started) {
  let last = "";
  while (Date.now() - started < 1900000) {
    const run = await read(
      page,
      `${record.taskApi}/extractions/${record.runId}`,
    );
    const first = run.requirements.find((item) =>
      item.sources.some((source) => source.status === "verified"),
    );
    if (first && !record.firstRequirement) {
      record.firstRequirement = first;
      record.firstRequirementApiSeconds = (Date.now() - started) / 1000;
    }
    const progress = JSON.stringify([
      run.status,
      run.progress.completed_parts,
      run.requests,
      run.error_code,
    ]);
    if (progress !== last) {
      save("progress", {
        status: run.status,
        parts: run.progress.completed_parts,
        requests: run.requests,
        error: run.error_code,
      });
      last = progress;
    }
    if (!["queued", "running", "cancelling"].includes(run.status)) return run;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error(
    "Stand exceeded the existing 1800-second workflow deadline plus observation margin",
  );
}
(async () => {
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  const context = await browser.newContext({
    baseURL: origin,
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();
  try {
    await expect
      .poll(
        async () => {
          try {
            return (await page.request.get("/api/health/ready")).status();
          } catch {
            return 0;
          }
        },
        { timeout: 30000 },
      )
      .toBe(200);
    if (inspectSource) {
      const failure = record.retry.failure;
      assert(failure?.source.version_id);
      const parsed = await read(
        page,
        `${record.taskApi}/document-versions/${failure.source.version_id}/parsed`,
      );
      assert.equal(parsed.sha256, record.source.sha256);
      const selected = parsed.fragments.find(
        (fragment) => fragment.fragment_id === failure.source.fragment_id,
      );
      const correct = parsed.fragments.find(
        (fragment) =>
          fragment.fragment_id === failure.matching_sources[0].fragment_id,
      );
      assert(
        selected && correct && correct.text.includes(failure.source.quote),
      );
      await page.goto(
        `${record.taskPath}/documents?version=${failure.source.version_id}&fragment=${selected.fragment_id}&run=${record.runId}`,
      );
      const fragment = page.locator(`#source-fragment-${selected.fragment_id}`);
      await expect(fragment).toBeVisible();
      await page.getByText("Документ целиком", { exact: true }).click();
      const correctedFragment = page.locator(
        `#source-fragment-${correct.fragment_id}`,
      );
      await expect(correctedFragment).toBeVisible();
      await correctedFragment.getByRole("link").first().click();
      await expect(correctedFragment).toHaveClass(/selected-fragment/);
      await expect(correctedFragment).toContainText(failure.source.quote);
      await page
        .getByRole("combobox", { name: "Тема", exact: true })
        .selectOption("light");
      if (
        (await page
          .locator("details.document-context")
          .getAttribute("open")) === null
      )
        await page.getByText("Документ целиком", { exact: true }).click();
      await expect(
        page.locator(`#source-fragment-${selected.fragment_id}`),
      ).toBeVisible();
      await correctedFragment.scrollIntoViewIfNeeded();
      await page.screenshot({
        path: path.join(evidence, `${mode}-A-original.png`),
      });
      save("source-readback", {
        version: parsed.version_id,
        sha256: parsed.sha256,
      });
    } else if (inspect) {
      await page.goto(`${record.taskPath}/requirements?run=${record.runId}`);
      const current = await read(
        page,
        `${record.taskApi}/extractions/${record.runId}`,
      );
      assert.deepEqual(hashes(current.requirements), record.retainedHashes);
      const expected = record.lastRecoveryResult || record.failedOrWaiting;
      assert.equal(current.status, expected.status);
      assert.equal(current.requests, expected.requests);
      await page.reload();
      assert.deepEqual(
        await read(page, `${record.taskApi}/extractions/${record.runId}`),
        current,
      );
      await captures(page, `${mode}-${input}-current`);
      save("read-only-inspection", {
        status: current.status,
        requests: current.requests,
        pageReload: true,
      });
    } else if (!resume) {
      record.browser = browser.version();
      record.traceStart = trace().length;
      await page.goto("/");
      record.connection = await read(page, "/api/model/connection");
      if (mode === "real") {
        assert.equal(record.connection.model, "gemini-3.1-flash-lite");
        assert.equal(record.connection.structured_mode, "json_text");
      }
      await page
        .getByRole("button", { name: /^Выбрать проект и задачу:/ })
        .click();
      await page
        .getByRole("button", { name: "Новая задача", exact: true })
        .click();
      await page
        .getByRole("textbox", { name: "Название задачи" })
        .fill(
          `P03 ${input} — ${mode === "real" ? "настоящая Gemini" : "управляемая соседняя цитата"}`,
        );
      await page
        .getByRole("button", { name: "Создать задачу", exact: true })
        .click();
      await expect(page).toHaveURL(/\/tasks\/[0-9a-f-]+$/);
      record.taskPath = new URL(page.url()).pathname;
      record.taskApi = "/api" + record.taskPath;
      const bytes = fs.readFileSync(path.join(root, profile[0]));
      record.source = {
        path: profile[0],
        sha256: crypto.createHash("sha256").update(bytes).digest("hex"),
      };
      await page.getByRole("link", { name: "Документы", exact: true }).click();
      await page
        .getByLabel("Новый документ", { exact: true })
        .setInputFiles(path.join(root, profile[0]));
      await page
        .getByRole("button", { name: "Загрузить документ", exact: true })
        .click();
      await expect(
        page.getByText(
          "Версия сохранена. Ранее загруженные версии доступны в истории.",
        ),
      ).toBeVisible();
      const documents = await read(page, `${record.taskApi}/documents`);
      record.version = documents[0].latest_version;
      assert.equal(record.version.sha256, record.source.sha256);
      const parsed = await read(
        page,
        `${record.taskApi}/document-versions/${record.version.version_id}/parsed`,
      );
      record.parsedFragments = parsed.fragments.length;
      fs.writeFileSync(
        path.join(state, `parsed-${input}.json`),
        JSON.stringify(parsed),
      );
      await page
        .getByRole("checkbox", {
          name: `Выбрать последнюю версию ${path.basename(profile[0])}`,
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
        runId: record.runId,
        fragments: record.parsedFragments,
      });
      const run = await terminal(page, started);
      record.workflowSeconds = (Date.now() - started) / 1000;
      record.failedOrWaiting = run;
      record.retainedHashes = hashes(run.requirements);
      record.requests = trace().slice(record.traceStart);
      if (record.firstRequirement) {
        await expect(
          page.locator(`#requirement-${record.firstRequirement.id}`),
        ).toBeVisible({ timeout: 30000 });
        record.firstRequirementUiSeconds = (Date.now() - started) / 1000;
        const source = record.firstRequirement.sources.find(
          (source) => source.status === "verified",
        );
        const fragment = parsed.fragments.find(
          (fragment) => String(fragment.fragment_id) === source.fragment_id,
        );
        assert(fragment && fragment.text.includes(source.quote));
        assert.equal(source.version_id, record.version.version_id);
        record.firstCitation = { source, exactInNamedFragment: true };
      }
      record.retry = await read(
        page,
        `${record.taskApi}/extractions/${record.runId}/retry`,
      );
      await captures(page, `${mode}-${input}-before`);
      await page.reload();
      const afterReload = await read(
        page,
        `${record.taskApi}/extractions/${record.runId}`,
      );
      assert.deepEqual(afterReload, run);
      save(
        mode === "controlled"
          ? "failed-awaiting-app-restart"
          : mode === "baseline"
            ? "baseline-error-reproduced"
            : "real-measurement-complete",
        {
          status: run.status,
          error: run.error_code,
          requests: run.requests,
          candidates: run.requirements.length,
          seconds: record.workflowSeconds,
        },
      );
    } else {
      const recoveryTraceStart = trace().length;
      await page.goto(`${record.taskPath}/requirements?run=${record.runId}`);
      const before = await read(
        page,
        `${record.taskApi}/extractions/${record.runId}`,
      );
      assert.deepEqual(hashes(before.requirements), record.retainedHashes);
      const admission = await read(
        page,
        `${record.taskApi}/extractions/${record.runId}/retry`,
      );
      assert.deepEqual(admission, record.retry);
      await page
        .getByRole("combobox", { name: "Тема", exact: true })
        .selectOption("light");
      await page.screenshot({
        path: path.join(evidence, `${mode}-A-after-restart.png`),
      });
      const failure = admission.failure;
      if (failure?.source.version_id) {
        await page
          .getByRole("link", { name: /Открыть проблемный фрагмент/ })
          .click();
        await expect(
          page.getByRole("region", {
            name: `${path.basename(profile[0])} · v1`,
          }),
        ).toBeVisible();
        await expect(
          page.locator(`#source-fragment-${failure.source.fragment_id}`),
        ).toBeVisible();
        await page.screenshot({
          path: path.join(evidence, `${mode}-A-original.png`),
        });
        await page.goBack();
      }
      if (failure?.matching_sources.length) {
        await page
          .getByRole("combobox", { name: "Правильный фрагмент" })
          .selectOption(failure.matching_sources[0].fragment_id);
        await page
          .getByRole("textbox", { name: "Причина исправления" })
          .fill(
            "Дословная цитата сверена с соседним фрагментом исходной редакции",
          );
      }
      const response = page.waitForResponse(
        (response) =>
          response.url().endsWith("/retry") &&
          response.request().method() === "POST",
      );
      const started = Date.now();
      if (failure?.matching_sources.length)
        await page
          .getByRole("button", { name: "Сохранить привязку и продолжить" })
          .click();
      else
        await page
          .getByRole("button", { name: /Продолжить анализ · повтор/ })
          .click();
      const accepted = await response;
      assert.equal(accepted.status(), 202);
      record.recoveryReceipt = await accepted.json();
      const result = await terminal(page, started);
      const recoveryRequests = trace().slice(recoveryTraceStart);
      record.recoveryRequests = [
        ...(record.recoveryRequests ?? []),
        ...recoveryRequests,
      ];
      record.requests = [...record.requests, ...recoveryRequests];
      record.lastRecoveryResult = result;
      record.lastRecoveryAdmission = await read(
        page,
        `${record.taskApi}/extractions/${record.runId}/retry`,
      );
      save("recovery-observed", {
        status: result.status,
        error: result.error_code,
        additionalModelCalls: recoveryRequests.length,
      });
      assert(
        ["completed", "waiting_input"].includes(result.status),
        result.error_code,
      );
      assert.deepEqual(hashes(result.requirements), record.retainedHashes);
      record.recovered = result;
      record.recoverySeconds = (Date.now() - started) / 1000;
      await captures(page, `${mode}-A-after`);
      await page.reload();
      assert.deepEqual(
        await read(page, `${record.taskApi}/extractions/${record.runId}`),
        result,
      );
      await page.screenshot({
        path: path.join(evidence, `${mode}-A-after-reload.png`),
      });
      save("recovered-after-restart-and-source-correction", {
        status: result.status,
        requests: result.requests,
        candidates: result.requirements.length,
        seconds: record.recoverySeconds,
      });
    }
  } catch (error) {
    save("observation-failed", { error: String(error).slice(0, 2000) });
    await page
      .screenshot({
        path: path.join(evidence, `${mode}-${input}-observation-failed.png`),
      })
      .catch(() => {});
    throw error;
  } finally {
    await browser.close();
  }
})().catch(() => {
  process.exitCode = 1;
});
