const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium, expect } = require(path.join(process.cwd(), 'frontend/node_modules/@playwright/test'));

(async () => {
  const record = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const label = process.argv[3] || record.label;
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ baseURL: process.env.P04_UI_ORIGIN || 'http://127.0.0.1:5174', viewport: { width: 1440, height: 900 } });
  try {
    const requirement = record.run.requirements.find(item => item.sources.some(source => source.status === 'verified' && source.locator?.kind === (label.includes('C') ? 'table_cell' : label.includes('A') ? 'page' : 'lines')));
    assert(requirement);
    const query = requirement.normalized_text.split(' ').slice(0, 2).join(' ');
    await page.goto(`/tasks/${record.task.task_id}/requirements?run=${record.run_id}&category=all&q=${encodeURIComponent(query)}`);
    const row = page.locator(`#requirement-${requirement.id}`);
    const sourceLink = row.getByRole('link', { name: /^Источник ·/ }).first();
    await expect(sourceLink).toBeVisible();
    await sourceLink.focus();
    await page.keyboard.press('Enter');
    const source = requirement.sources.find(item => item.status === 'verified');
    await expect(page.locator(`#source-fragment-${source.fragment_id}`)).toBeFocused();
    await page.screenshot({ path: path.join('docs/technical/evidence/pilot-P04', `${label}-source.png`) });
    const back = page.getByRole('link', { name: 'Вернуться к требованию', exact: true });
    await expect(back).toBeVisible();
    await expect(page.getByText(`Проверяем требование: ${requirement.normalized_text}`, { exact: true })).toBeVisible();
    await page.reload();
    await expect(back).toBeVisible();
    await back.focus();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('searchbox', { name: 'Поиск требований' })).toHaveValue(query);
    await expect(row).toHaveAttribute('aria-selected', 'true');
    await expect(row).toBeFocused();
    console.log(JSON.stringify({ label, verified: true, requirement: requirement.id, source, browser: browser.version(), reload: true, keyboardReturn: true }));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
