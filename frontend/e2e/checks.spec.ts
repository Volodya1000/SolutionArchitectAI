import { test, expect, type Page } from '@playwright/test';
import { resolve } from 'node:path';
import {
  cleanTask,
  rejectProposal,
  readyProposal,
  firstDesign,
  acceptChild,
  architectureState,
} from './design-helpers';
import {
  zDraftView,
  zCheckJournal,
  zCheckRecord,
  zProposalReceipt,
} from '../src/shared/api/generated/zod.gen';

test.skip(process.env['P08_REPLAY'] !== '1', 'Requires the disposable P08 PDF replay server.');
test.use({ viewport: { width: 1920, height: 1080 }, colorScheme: 'light', locale: 'ru-RU' });
const output = process.env['P08_EVIDENCE'];
const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
async function capture(page: Page, name: string) {
  if (output)
    await page.screenshot({ path: resolve(output, name + '.png'), animations: 'disabled' });
}
async function prepare(page: Page) {
  const { task_id: id } = await cleanTask(page);
  const path = '/tasks/' + id;
  const root = '/api' + path;
  await page.goto(path + '/documents');
  await page
    .getByLabel('Новый документ', { exact: true })
    .setInputFiles('../docs/technical/evidence/example-live-audit/parts-i-ii.pdf');
  await button(page, 'Загрузить документ').click();
  await page.getByRole('checkbox', { name: 'Выбрать последнюю версию parts-i-ii.pdf' }).check();
  await button(page, 'Извлечь требования').click();
  await page.getByRole('link', { name: 'Перейти к проектированию' }).click({ timeout: 35000 });
  await expect(page.getByRole('checkbox', { name: /Использовать анализ/ })).toHaveCount(0);
  await button(page, 'Подготовить черновик').click();
  const first = await firstDesign(page, root);
  await acceptChild(page, root, first);
  return id;
}

test('A · срок, отказ, принятие и история', async ({ page }) => {
  test.setTimeout(150000);
  page.setDefaultTimeout(25000);
  const id = await prepare(page);
  const path = '/tasks/' + id;
  const root = '/api' + path;
  const initial = await architectureState(page, root);
  const draft = zDraftView.parse(
    await (await page.request.get(root + '/architecture-draft')).json(),
  );
  expect(draft.model?.requirements).toHaveLength(48);
  const before = process.env['P08_BASE'];
  if (before) {
    await page.goto(before + path);
    await expect(page.getByText('Нет сводки')).toBeVisible();
    await capture(page, 'before');
  }
  await page.goto(path);
  await page.getByRole('link', { name: 'Открыть проверки' }).click({ timeout: 7000 });
  expect(initial.version).toBe(2);
  const journal = root + '/architecture-checks/runs';
  const history = async () => zCheckJournal.parse(await (await page.request.get(journal)).json());
  const req = page.getByRole('group', { name: 'Требование', exact: true });
  const source = page.getByRole('group', { name: 'Точная цитата', exact: true });
  const flow = page.getByLabel('Проверяемый поток');
  const choose = async (code: string, quote: string, name: string) => {
    const item = draft.model!.requirements.find((r) => r.original_text.startsWith(code))!;
    const pin = item.evidence.find((s) => s.quote?.includes(quote))!;
    await req.getByRole('searchbox').fill(code);
    await req.getByRole('button').filter({ hasText: code }).click();
    await source.getByRole('searchbox').fill(quote);
    await source.getByRole('button').filter({ hasText: quote }).click();
    await expect(source.getByRole('link', { name: /Сверить с документом/ })).toHaveAttribute(
      'href',
      new RegExp(pin.fragment_id!),
    );
    await flow.selectOption(draft.model!.relationships.find((r) => r.name === name)!.id);
  };
  const run = async (name: string) => {
    const saved = page.waitForResponse(
      (r) => r.url().endsWith(journal) && r.request().method() === 'POST',
    );
    await expect(button(page, name)).toBeEnabled();
    await button(page, name).press('Enter');
    const response = await saved;
    expect(response.status()).toBe(200);
    const report = zCheckRecord.parse(await response.json());
    await expect(page).toHaveURL(new RegExp(report.command.operation_id));
    return report;
  };
  await choose('R-02', '06:15', 'Передача справочника');
  await page.getByLabel('Не позднее', { exact: true }).fill('06:15');
  await page
    .getByLabel('Вне проверки')
    .fill('Выгрузка к 05:45, старт в 06:00 UTC и готовность до обработки продаж.');
  const action = 'Подтвердить привязку и проверить';
  const violation = await run(action);
  expect(violation).toMatchObject({ outcome: 'violation', actual: null, verified: true });
  expect(await (await page.request.post(journal, { data: violation.command })).json()).toEqual(
    violation,
  );
  const changed = {
    ...violation.command,
    declaration: { ...violation.command.declaration, limit: '06:16' },
  };
  expect((await page.request.post(journal, { data: changed })).status()).toBe(409);
  const other = await cleanTask(page);
  expect(
    (
      await page.request.post('/api/tasks/' + other.task_id + '/architecture-checks/runs', {
        data: violation.command,
      })
    ).status(),
  ).toBe(404);
  expect((await history()).history).toEqual([violation]);
  await page.goto(path);
  await expect(page.getByRole('region', { name: 'Сводка проверок' })).toContainText('N-01');
  await capture(page, 'overview');
  await page.getByRole('link', { name: 'Открыть проверки' }).click();
  await expect(page.getByRole('article')).toContainText('06:15 UTC');
  await expect(page.getByRole('link', { name: 'Предложить исправление' })).toBeVisible();
  await expect(page.getByRole('link', { name: /Открыть источник/ })).toContainText(
    'parts-i-ii.pdf',
  );
  await capture(page, 'violation');
  await layouts(page);
  await page.getByRole('link', { name: /Открыть поток/ }).click();
  await expect(page.getByRole('dialog')).toContainText('Передача справочника', { timeout: 15000 });
  await page.goBack();
  await expect(page.getByRole('article')).toContainText('Не задан');
  const link = page.getByRole('link', { name: /Открыть источник/ });
  const [doc] = await Promise.all([page.waitForEvent('popup'), link.press('Enter')]);
  await expect(doc).toHaveURL(new RegExp(violation.source.fragment_id!));
  await expect(doc.getByText(/закончить обновление до 06:15/).first()).toBeVisible();
  await doc.close();
  await page.getByLabel('Способ проверки').selectOption('reading');
  await choose('R-04', 'Аналитик', 'Чтение продаж');
  await page.getByLabel('Проверенная часть').fill('Чтение продаж для сводки за выбранный день.');
  await page
    .getByLabel('Основание подтверждения')
    .fill(
      'Проверены направление возврата данных и получатель. Границы окна и пустой результат требуют отдельной проверки.',
    );
  const human = await run('Подтвердить проверенную часть');
  await expect(page.getByRole('article')).toContainText(
    'Остальные условия требования не подтверждены',
  );
  await page.getByRole('button', { name: /№2 · Нарушение срока/ }).click();
  await page.getByRole('link', { name: 'Предложить исправление' }).press('Enter');
  await button(page, 'Создать обсуждение проекта').click();
  await expect(page.getByLabel('Вопрос или правка')).toHaveValue(/06:15 UTC/);
  const prepareFix = async () => {
    await page.getByLabel('Использовать принятый анализ для правки').check();
    await expect(button(page, 'Подготовить правку')).toBeEnabled({ timeout: 12000 });
    const sent = page.waitForResponse(
      (r) => r.url().endsWith('/proposals') && r.request().method() === 'POST',
    );
    await button(page, 'Подготовить правку').press('Enter');
    const receipt = zProposalReceipt.parse(await (await sent).json());
    const proposal = await readyProposal(page, root, receipt.proposal_id);
    expect(proposal.data_subject_id).toBe(violation.command.declaration.flow_id);
    expect(proposal.diff.some((row) => row.after?.includes('06:15 UTC'))).toBe(true);
    await expect(page.getByRole('region', { name: 'Предложенные изменения' })).toContainText(
      '06:15 UTC',
    );
    return proposal;
  };
  const first = await prepareFix();
  await page
    .getByRole('region', { name: 'Предложенные изменения' })
    .evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await capture(page, 'proposal');
  await rejectProposal(page, root, first, 'Поясните последствия для обработки продаж.');
  expect(await architectureState(page, root)).toEqual(initial);
  await capture(page, 'rejected');
  const child = await prepareFix();
  expect(child.parent_proposal_id).toBe(first.proposal_id);
  await acceptChild(page, root, child);
  const updated = await architectureState(page, root);
  expect(updated.version).toBe(3);
  expect(updated.head).toBe(initial.head);
  expect(updated.digest).not.toBe(initial.digest);
  await page.goto(path);
  await expect(page.getByRole('region', { name: 'Сводка проверок' })).toContainText(
    'Сроки не проверены',
  );
  await page.getByRole('link', { name: 'Открыть проверки' }).click();
  const passed = await run(action);
  expect(passed).toMatchObject({ outcome: 'passed', actual: '06:15 UTC' });
  await page.reload();
  await expect(page.getByRole('article')).toContainText('Срок соблюдён');
  await expect(page.getByRole('button', { name: /Частично подтверждено/ })).toContainText(
    'Актуально',
  );
  await expect(page.getByRole('link', { name: /Открыть поток/ })).toBeVisible();
  await page
    .getByRole('heading', { name: 'История проверок' })
    .evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await capture(page, 'history');
  await page.getByLabel('Исход проверки').selectOption('passed');
  await expect(page.getByRole('button', { name: /№2 · Нарушение срока/ })).toHaveCount(0);
  await page.getByLabel('Исход проверки').selectOption('');
  await page.getByRole('button', { name: /№2 · Нарушение срока/ }).click();
  await expect(page.getByRole('article')).toContainText('Не задан');
  expect((await history()).history).toEqual([passed, human, violation]);
  await page.goto(path + '/chats/' + child.chat_id);
  await expect(page.getByRole('region', { name: 'Сводка проверок' }).first()).toContainText('N-01');
  await expect(page.getByText(/Открытых вопросов · 0/).first()).toBeVisible();
  await capture(page, 'risk');
  const href = await page
    .getByRole('link', { name: 'Открыть проверки' })
    .first()
    .getAttribute('href');
  await page.goto(path);
  await expect(page.getByRole('link', { name: 'Открыть проверки' })).toHaveAttribute('href', href!);
  await expect(page.getByRole('region', { name: 'Сводка проверок' })).toContainText(
    'Проверен только срок',
  );
  await capture(page, 'after');
});

async function layouts(page: Page) {
  for (const [width, height] of [
    [1440, 900],
    [390, 844],
  ] as const) {
    await page.setViewportSize({ width, height });
    for (const colorScheme of ['dark', 'light'] as const) {
      await page.emulateMedia({ colorScheme });
      await expect
        .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
        .toBeLessThanOrEqual(width);
      await capture(page, 'checks-' + width + '-' + colorScheme);
    }
  }
  await page.setViewportSize({ width: 1920, height: 1080 });
}
