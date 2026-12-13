const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium, expect } = require(path.join(process.cwd(), 'frontend/node_modules/@playwright/test'));
(async () => {
  const record = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const label = process.argv[3] || record.label;
  const output = path.join('docs/technical/evidence/pilot-P04/continuation-2026-12-13', 'ui');
  fs.mkdirSync(output, { recursive: true });
  const kind = record.file.endsWith('.docx') ? 'table_cell' : record.file.endsWith('.pdf') ? 'page' : 'lines';
  const candidates = record.run.requirements.filter(item => item.category === 'functional' && item.normalized_text.toLocaleLowerCase().includes('е') && item.sources.some(source => source.status === 'verified' && source.locator.kind === kind));
  const requirement = candidates.at(-1);
  assert(requirement);
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ baseURL: process.env.P04_UI_ORIGIN || 'http://127.0.0.1:5174', viewport: { width: 1440, height: 900 } });
  if (process.env.P04_DISABLE_SCROLL_ANCHOR === '1') await page.addInitScript(() => document.addEventListener('DOMContentLoaded', () => {
    const style = document.createElement('style');
    style.textContent = '.workspace-content { overflow-anchor: none; }';
    document.head.append(style);
  }));
  try {
    await page.goto(`/tasks/${record.task.task_id}/requirements?run=${record.run_id}&category=functional&q=${encodeURIComponent('е')}`);
    const row = page.locator(`#requirement-${requirement.id}`);
    const sourceLink = row.getByRole('link', { name: /^Источник ·/ }).first();
    await sourceLink.scrollIntoViewIfNeeded();
    await sourceLink.focus();
    const before = await page.locator('[data-source-register]').evaluate(element => ({top:element.scrollTop,left:element.scrollLeft,maximum:element.scrollHeight-element.clientHeight,contentTop:element.closest('.workspace-content').scrollTop,contentMaximum:element.closest('.workspace-content').scrollHeight-element.closest('.workspace-content').clientHeight}));
    assert(before.maximum > 0 && before.top > 0, 'Must exercise a genuinely scrolled register');
    await page.keyboard.press('Enter');
    const source = requirement.sources.find(item => item.status === 'verified');
    await expect(page.locator(`#source-fragment-${source.fragment_id}`)).toBeFocused();
    const back = page.getByRole('link', { name: 'Вернуться к требованию', exact: true });
    await expect(back).toBeVisible();
    await page.screenshot({path:path.join(output,`${label}-source.png`)});
    await page.reload();
    await expect(back).toBeVisible();
    await back.focus();
    await page.keyboard.press('Enter');
    await expect(row).toHaveAttribute('aria-selected','true');
    await expect(row).toBeFocused();
    await expect(page.getByRole('searchbox',{name:'Поиск требований'})).toHaveValue('е');
    assert.equal(new URL(page.url()).searchParams.get('category'),'functional');
    const readPosition = () => page.locator('[data-source-register]').evaluate(element => ({top:element.scrollTop,left:element.scrollLeft,contentTop:element.closest('.workspace-content').scrollTop,contentMaximum:element.closest('.workspace-content').scrollHeight-element.closest('.workspace-content').clientHeight}));
    await expect.poll(async () => {
      const current = await readPosition();
      return ['top','left','contentTop'].every(key => Math.abs(before[key]-current[key])<=2);
    }, {timeout:5000}).toBe(true);
    const after = await readPosition();
    fs.writeFileSync(path.join(output,`${label}-positions.json`),JSON.stringify({before,after,stored:await page.evaluate(()=>Object.fromEntries(Object.entries(sessionStorage).filter(([key])=>key.startsWith('source-return:'))))},null,2));
    for(const key of ['top','left','contentTop']) assert(Math.abs(before[key]-after[key])<=2,`${key}: ${before[key]} -> ${after[key]}`);
    await page.screenshot({path:path.join(output,`${label}-returned.png`)});
    fs.writeFileSync(path.join(output,`${label}.json`),JSON.stringify({label,run_id:record.run_id,requirement:requirement.id,source,before,after,filter:'functional',query:'е',reload:true,keyboardReturn:true,browser:browser.version()},null,2));
    console.log(JSON.stringify({label,passed:true,before,after}));
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
