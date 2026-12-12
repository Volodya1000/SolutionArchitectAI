// Explicit synthetic operator decisions, submitted only in response to saved questions.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium, expect } = require(
  path.resolve("frontend/node_modules/@playwright/test"),
);
const label = process.argv[2];
assert(["B", "C"].includes(label));
const original = JSON.parse(
  fs.readFileSync(path.join(__dirname, `protocol-${label}.json`)),
);
const output = path.join(__dirname, `continuation-${label}.json`);
const capture = process.argv[3] === "capture";
const inspect = process.argv[3] === "inspect" || capture;
assert(
  inspect || !fs.existsSync(output),
  "Preserve the existing continuation; do not overwrite an attempt",
);
const record = inspect
  ? JSON.parse(fs.readFileSync(output))
  : {
      label,
      applicationSha: original.applicationSha,
      startedAt: new Date().toISOString(),
      mode: "real model; synthetic operator; no independent architect",
      events: [],
      decisions: [],
    };
const origin = process.env.P01_UI_ORIGIN || "http://127.0.0.1:18080";
function save(stage, value = {}) {
  record.events.push({ stage, at: new Date().toISOString(), ...value });
  fs.writeFileSync(output, JSON.stringify(record, null, 2) + "\n");
  console.log(JSON.stringify({ label, stage, ...value }));
}
async function read(page, suffix) {
  const response = await page.request.get(
    `${original.taskApi}/extractions/${original.runId}${suffix}`,
  );
  assert(response.ok());
  return response.json();
}
function decision(question) {
  if (
    label === "B" &&
    question.gap_key.endsWith(":booking_conflict_resolution_mechanism")
  )
    return {
      kind: "answer",
      text: "Дополнительный приоритет победителя не требуется. Подтверждение получает один запрос, остальные видят конфликт и обновлённую занятость. Конкретный технический механизм предлагает проектировщик.",
      basis:
        "Синтетическое решение оператора в ответ на вопрос; сохраняет ограничение BRD о единственной подтверждённой брони.",
    };
  if (label === "B" && question.gap_key.endsWith(":working_day_definition"))
    return {
      kind: "assumption",
      text: "Для синтетического испытания рабочими считаются понедельник–пятница по местному времени офиса; праздничные дни пока не исключаются.",
      basis:
        "В BRD нет календаря праздников. Это явное допущение испытания, а не извлечённый факт.",
      responsible: "Роль владельца офиса в синтетическом испытании",
      verification_condition:
        "До реального использования получить календарь рабочих и праздничных дней офиса.",
      consequences: "В праздник может оказаться доступным бронирование.",
      mitigation:
        "Не использовать синтетический календарь как подтверждённый корпоративный.",
    };
  if (
    label === "C" &&
    /24/.test(question.text + question.basis) &&
    /48/.test(question.text + question.basis)
  )
    return {
      kind: "answer",
      text: "Применяем 24 часа с момента подтверждения. Это решение заменяет срок 48 часов.",
      basis:
        "Ответ на обнаруженное противоречие в синтетическом сценарии C; обе исходные цитаты остаются в истории.",
    };
  if (
    label === "C" &&
    /отказ|недоступ|недоступн/i.test(question.text) &&
    /склад/i.test(question.text)
  )
    return {
      kind: "answer",
      text: "Не подтверждать новый резерв до ответа склада.",
      basis:
        "Явное решение синтетического сценария C в ответ на вопрос об отказе склада.",
    };
  return null;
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
  });
  const page = await context.newPage();
  try {
    if (!inspect) {
      record.before = await read(page, "/clarifications");
      record.beforeRun = await read(page, "");
    }
    await page.goto(`${original.taskPath}/questions?run=${original.runId}`);
    if (capture) {
      const view = await read(page, "/clarifications");
      const saved = view.decisions.find(
        (item) =>
          item.text ===
          "Применяем 24 часа с момента подтверждения. Это решение заменяет срок 48 часов.",
      );
      assert(saved, "Saved C decision not found");
      await page.goto(
        `${original.taskPath}/questions?run=${original.runId}&questions=all&question=${saved.question_id}#decision-${saved.decision_id}`,
      );
      const answer = page.locator(`#decision-${saved.decision_id}`);
      await expect(answer).toContainText(saved.text);
      await answer.evaluate((element) =>
        element.scrollIntoView({ block: "center" }),
      );
      await page.screenshot({
        path: path.join(__dirname, `${label}-saved-answer-after-restart.png`),
      });
      const question = view.questions.find(
        (item) => item.id === saved.question_id,
      );
      record.savedDecisionCapture = {
        decisionId: saved.decision_id,
        questionId: saved.question_id,
        text: saved.text,
        questionStatus: question.status,
        mandatoryConflictResolved: question.mandatory_conflict_resolved,
      };
      save(
        "saved-decision-captured-after-restart",
        record.savedDecisionCapture,
      );
      return;
    }
    for (const question of (inspect ? [] : record.before.questions).filter(
      (item) => item.status === "open",
    )) {
      const selected = decision(question);
      if (!selected) continue;
      record.decisions.push({
        questionId: question.id,
        questionText: question.text,
        ...selected,
      });
      save("decision-frozen-before-submission", {
        question: question.id,
        kind: selected.kind,
      });
      const card = page.locator(`#question-${question.id}`);
      await card
        .getByRole("textbox", { name: "Ответ архитектора", exact: true })
        .fill(selected.text);
      await card
        .getByRole("textbox", { name: "Основание ответа", exact: true })
        .fill(selected.basis);
      if (selected.kind === "assumption") {
        await card
          .getByRole("checkbox", { name: "Принять как допущение" })
          .check();
        for (const [field, title] of Object.entries({
          responsible: "Ответственный",
          verification_condition: "Условие проверки",
          consequences: "Последствия",
          mitigation: "Способ снижения риска",
        }))
          await card
            .getByRole("textbox", { name: title, exact: true })
            .fill(selected[field]);
      }
      const response = page.waitForResponse(
        (response) =>
          response.url().endsWith(`/questions/${question.id}/answers`) &&
          response.request().method() === "POST",
      );
      await card
        .getByRole("button", {
          name:
            selected.kind === "answer"
              ? "Сохранить ответ"
              : "Принять допущение",
          exact: true,
        })
        .click();
      const saved = await response;
      assert(saved.ok(), await saved.text());
      save("decision-saved", {
        question: question.id,
        response: await saved.json(),
      });
    }
    if (!inspect) record.afterAnswers = await read(page, "/clarifications");
    record.unansweredBlockers = record.afterAnswers.questions.filter(
      (question) =>
        question.blocking &&
        (question.status === "open" ||
          (question.mandatory_conflict &&
            !question.mandatory_conflict_resolved)),
    );
    await page.screenshot({
      path: path.join(__dirname, `${label}-answers.png`),
    });
    if (record.unansweredBlockers.length) {
      save("needs-business-input", {
        questions: record.unansweredBlockers.map((item) => item.id),
      });
      return;
    }
    const started = Date.now();
    save("automatic-resume-observed-after-final-blocking-answer");
    while (Date.now() - started < 1860000) {
      record.afterResume = await read(page, "/clarifications");
      record.afterRun = await read(page, "");
      if (
        !record.afterResume.resume_pending &&
        !["running", "queued", "cancelling"].includes(record.afterRun.status) &&
        (record.afterRun.requests > record.beforeRun.requests ||
          record.afterResume.cycle > record.before.cycle ||
          ["completed", "failed"].includes(record.afterRun.status))
      ) {
        save("resume-terminal", {
          status: record.afterRun.status,
          requests: record.afterRun.requests,
          seconds: (Date.now() - started) / 1000,
        });
        break;
      }
      await new Promise((resolve) => setTimeout(resolve, 1000));
    }
    assert(
      record.afterRun && !record.afterResume.resume_pending,
      "Resume did not settle",
    );
    await page.reload();
    assert.deepEqual(await read(page, "/clarifications"), record.afterResume);
    save("resume-readback-after-reload");
    await page.screenshot({
      path: path.join(__dirname, `${label}-after-resume.png`),
    });
  } catch (error) {
    save("measurement-error", { message: error.message });
    await page.screenshot({
      path: path.join(__dirname, `${label}-continuation-error.png`),
    });
    throw error;
  } finally {
    await context.close();
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
