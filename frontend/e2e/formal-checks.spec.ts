import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { z } from 'zod';
import {
  zCheckJournal,
  zDiagramChoice,
  zDiscussionView,
  zFormalCheckReceipt,
  zFormalCheckRun,
} from '../src/shared/api/generated/zod.gen';

type Journal = z.infer<typeof zCheckJournal>;
type Check = Journal['results'][number];
const taskId = process.env['STAGE13A_TASK_ID'] ?? 'unconfigured';
const root = `/tasks/${taskId}`;
const api = `/api${root}/architecture-checks`;
const output = resolve(
  process.env['STAGE13A_SCREENSHOT_DIR'] ?? '../.build/formal-checks-stage13a',
);
const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});
test.skip(
  process.env['STAGE13A_DISPOSABLE_RUNTIME'] !== '1',
  'Requires the separate stage13a PostgreSQL/Git/PlantUML runtime and a public synthetic scenario; does not evaluate real model quality.',
);

test('formal journal retains exact snapshot and all outcomes across layouts and pinned navigation', async ({
  page,
}) => {
  test.setTimeout(180_000);
  const source = await initialSource(page);
  const before = await draftState(page);
  const run = await startRun(page, source);
  const journal = zCheckJournal.parse(
    await (await page.request.post(`${api}/journal`, { data: { source, run_id: run.id } })).json(),
  );
  expect(new Set(journal.results.map((row) => row.outcome))).toEqual(
    new Set(['passed', 'violation', 'not_applicable', 'not_checked']),
  );
  const violation = journal.results.find(
    (row) => row.category === 'declared_rule' && row.outcome === 'violation',
  );
  if (!violation || !violation.fix_context.eligible)
    throw new Error(
      'Synthetic oracle requires an actionable declared-rule violation on the current draft',
    );
  await mkdir(output, { recursive: true });
  const address = checkAddress(source, run.id, { journal: '1' });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.goto(address);
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await expect(
        page.getByRole('heading', { name: 'Проверка выбранной редакции' }),
      ).toBeVisible();
      await verifyLayout(page, width);
      await capture(page, `summary-${width}-${theme}`);
      const full = page.getByRole('region', { name: 'Полный журнал формальных проверок' });
      await expect(full.getByRole('row')).toHaveCount(journal.results.length + 1);
      await full.scrollIntoViewIfNeeded();
      await verifyLayout(page, width);
      await capture(page, `full-journal-${width}-${theme}`);
      await activate(page, full.getByRole('button', { name: violation.title, exact: true }));
      const dialog = page.getByRole('dialog', { name: violation.title, exact: true });
      await expect(dialog.getByText('Нарушение', { exact: true })).toBeVisible();
      await expect(dialog.getByText(`Проверка: ${violation.id}`, { exact: true })).toBeHidden();
      await verifyLayout(page, width);
      await capture(page, `violation-${width}-${theme}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      await page.keyboard.press('Escape');
      await expect(dialog).toBeHidden();
    }
  }
  await verifyPinnedNavigation(page, violation);
  await verifyFixForm(page, violation);
  expect(await draftState(page)).toEqual(before);
  await writeFile(
    resolve(output, 'manifest.json'),
    JSON.stringify(
      {
        scenario: 'public_persisted_synthetic_formal_checks',
        semantic_model_evaluation: false,
        task_id: taskId,
        source,
        run_id: run.id,
        check_id: violation.id,
        outcomes: ['passed', 'violation', 'not_applicable', 'not_checked'],
        widths: [1440, 390],
        height: 900,
        themes: ['light', 'dark'],
      },
      null,
      2,
    ),
  );
});

async function initialSource(page: Page) {
  const response = await page.request.get(`/api${root}/diagram-sources`);
  expect(response.ok()).toBe(true);
  const choices = z.array(zDiagramChoice).parse(await response.json());
  const requested = process.env['STAGE13A_DRAFT_VERSION'];
  const choice = choices.find(
    (item) =>
      item.source.kind === 'draft' && (!requested || item.source.version === Number(requested)),
  );
  if (!choice) throw new Error('Prepared stage13a draft snapshot is missing');
  return choice.source;
}

async function startRun(page: Page, source: Journal['source']) {
  await page.goto(checkAddress(source));
  const start = page.getByRole('button', { name: /^(Запустить|Повторить) формальные проверки$/ });
  await expect(start).toBeEnabled();
  const responsePromise = page.waitForResponse(
    (response) => response.url().endsWith(`${api}/runs`) && response.request().method() === 'POST',
  );
  await activate(page, start);
  const response = await responsePromise;
  expect(response.status()).toBe(202);
  const receipt = zFormalCheckReceipt.parse(await response.json());
  expect(receipt.source).toEqual(source);
  await expect
    .poll(
      async () =>
        zFormalCheckRun.parse(
          await (await page.request.get(`${api}/runs/${receipt.run_id}`)).json(),
        ).status,
    )
    .toBe('completed');
  return zFormalCheckRun.parse(
    await (await page.request.get(`${api}/runs/${receipt.run_id}`)).json(),
  );
}

async function verifyPinnedNavigation(page: Page, row: Check) {
  await page.goto(checkAddress(row.evaluated_source, row.run_id, { check: row.id }));
  const dialog = page.getByRole('dialog', { name: row.title, exact: true });
  const subject = row.subjects.find((item) => item.model_href);
  if (!subject?.model_href) throw new Error('Violation requires a placed subject');
  const modelLink = dialog.getByRole('link', { name: subject.name, exact: true });
  const href = await modelLink.getAttribute('href');
  if (!href) throw new Error('Pinned model link is missing');
  expect(JSON.parse(new URL(href, page.url()).searchParams.get('snapshot')!) as unknown).toEqual(
    row.evaluated_source,
  );
  await modelLink.click();
  await expect(page.getByRole('region', { name: 'Модель и схемы', exact: true })).toBeVisible();
  expect(JSON.parse(new URL(page.url()).searchParams.get('snapshot')!) as unknown).toEqual(
    row.evaluated_source,
  );
  await page.goBack();
  await activate(page, dialog.getByRole('button', { name: 'Обсудить проверку', exact: true }));
  await expect(page.getByText('Обсуждение формальной проверки', { exact: true })).toBeVisible();
  const chatId = new URL(page.url()).pathname.split('/').at(-1)!;
  const discussion = zDiscussionView.parse(
    await (await page.request.get(`/api${root}/chats/${chatId}/discussion`)).json(),
  );
  expect(discussion.architecture_check).toMatchObject({
    run_id: row.run_id,
    source: row.evaluated_source,
    check: { id: row.id },
  });
  await capture(page, 'pinned-check-discussion-390-dark');
  await page
    .getByRole('link', { name: 'Вернуться к проверке выбранной редакции', exact: true })
    .click();
  await expect(page.getByRole('dialog', { name: row.title, exact: true })).toBeVisible();
  expect(new URL(page.url()).searchParams.get('run')).toBe(row.run_id);
}

async function verifyFixForm(page: Page, row: Check) {
  await activate(
    page,
    page.getByRole('dialog').getByRole('button', { name: 'Подготовить исправление', exact: true }),
  );
  await expect(page.getByText('Обсуждение формальной проверки', { exact: true })).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Требование', exact: true })).toBeDisabled();
  await expect(page.getByRole('combobox', { name: 'Логический вид', exact: true })).toBeDisabled();
  await expect(page.getByRole('textbox', { name: 'Запрос изменения', exact: true })).toHaveValue(
    new RegExp(row.details.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')),
  );
  await expect(
    page.getByRole('button', { name: 'Получить предложение', exact: true }),
  ).toBeDisabled();
  await capture(page, 'bound-fix-request-390-dark');
}

function checkAddress(
  source: Journal['source'],
  runId?: string,
  extra: Record<string, string> = {},
) {
  return `${root}/checks?${new URLSearchParams({ snapshot: JSON.stringify(source), ...(runId ? { run: runId } : {}), ...extra }).toString()}`;
}

async function draftState(page: Page): Promise<unknown> {
  const response = await page.request.get(`/api${root}/architecture-draft`);
  expect(response.ok()).toBe(true);
  return response.json() as Promise<unknown>;
}

async function activate(page: Page, control: Locator) {
  await control.focus();
  await expect(control).toBeFocused();
  await page.keyboard.press('Enter');
}

async function verifyLayout(page: Page, width: number) {
  const dimensions = await page.evaluate(() => ({
    width: document.documentElement.scrollWidth,
    height: document.documentElement.scrollHeight,
    viewport: innerHeight,
  }));
  expect(dimensions.width).toBeLessThanOrEqual(width);
  expect(dimensions.height).toBeLessThanOrEqual(dimensions.viewport);
  const visible = await page.locator('.workspace > main').evaluate((element) => {
    const clone = element.cloneNode(true) as HTMLElement;
    clone.querySelectorAll('details:not([open])').forEach((entry) => entry.remove());
    return clone.textContent;
  });
  expect(visible).not.toMatch(/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9-]{23}/i);
  expect(visible).not.toMatch(/[a-f0-9]{40,64}/i);
}

async function capture(page: Page, name: string) {
  await page.screenshot({ path: resolve(output, `${name}.png`), animations: 'disabled' });
}
