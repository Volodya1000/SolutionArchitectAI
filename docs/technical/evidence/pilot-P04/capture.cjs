const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium, expect } = require(path.join(process.cwd(), 'frontend/node_modules/@playwright/test'));

(async () => {
  const record = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const label = process.argv[3] || record.label;
  const output = path.join(process.cwd(), 'docs/technical/evidence/pilot-P04');
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ baseURL: process.env.P04_UI_ORIGIN || 'http://127.0.0.1:5174' });
  try {
    await page.goto(`/tasks/${record.task.task_id}/requirements?run=${record.run_id}`);
    await expect(page.getByRole('table', { name: 'Кандидаты требований' })).toBeVisible({ timeout: 30000 });
    for (const [width, height] of [[1440, 900], [390, 844]]) {
      await page.setViewportSize({ width, height });
      for (const theme of ['light', 'dark']) {
        await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
        await page.getByRole('heading', { name: 'Реестр требований', exact: true }).scrollIntoViewIfNeeded();
        assert((await page.evaluate(() => document.documentElement.scrollWidth)) <= width);
        await page.screenshot({ path: path.join(output, `${label}-${width}-${theme}.png`) });
      }
    }
    console.log(JSON.stringify({ label, browser: browser.version(), url: page.url() }));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
