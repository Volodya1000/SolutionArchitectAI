const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium, expect } = require(path.join(process.cwd(), 'frontend/node_modules/@playwright/test'));

(async () => {
  const record = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const label = process.argv[3];
  const origin = process.env.P04_UI_ORIGIN || 'http://127.0.0.1:5174';
  const browser = await chromium.launch();
  const page = await browser.newPage({ baseURL: origin, viewport: { width: 1440, height: 900 } });
  try {
    const response = await page.request.get(`${record.task_api}/extractions/${record.run_id}/clarifications`);
    assert.equal(response.status(), 200);
    const view = await response.json();
    const question = view.questions.find(item => item.mandatory_conflict);
    assert(question && question.sources.length >= 2);
    await page.goto(`/tasks/${record.task.task_id}/questions?run=${record.run_id}&question=${question.id}`);
    const card = page.locator(`#question-${question.id}`);
    await expect(card).toBeVisible();
    await card.getByText(/^Источники вопроса:/).click();
    for (const source of question.sources) await expect(card.getByText(source.quote, { exact: true })).toBeVisible();
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
      await card.screenshot({ path: `docs/technical/evidence/pilot-P04/${label}-${width}.png` });
    }
    console.log(JSON.stringify({ question: question.id, status: question.status, quotes: question.sources, decisions: view.decisions.filter(item => item.question_id === question.id), browser: browser.version() }));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
