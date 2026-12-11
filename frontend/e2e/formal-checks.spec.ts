import { mkdir, writeFile } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { z } from 'zod';
import {
  zCheckJournal,
  zDiagramSourceOutput,
  zRiskVerificationPin,
  zModelData,
  zDiagramChoice,
  zDiscussionView,
  zFormalCheckReceipt,
  zFormalCheckRun,
  zProposalReceipt,
  zProposalView,
  zStartProposal,
  zManualCoverageView,
  zModelView,
  zConfirmManualCoverage,
  zDocumentVersionView,
  zRiskVerificationView,
  zConfirmRiskVerification,
} from '../src/shared/api/generated/zod.gen';

type Journal = z.infer<typeof zCheckJournal>;
type Check = Journal['results'][number];
const scenarioSchema = z.object({
  task_id: z.uuid(),
  source: zDiagramSourceOutput,
  historical_source: zDiagramSourceOutput,
  historical_run_id: z.uuid(),
  flow_id: z.uuid(),
  manual_requirement_id: z.uuid(),
  proposal_requirement_id: z.uuid(),
  view_id: z.uuid(),
  protocol_version_id: z.uuid(),
  risk: zRiskVerificationPin,
  semantic_model_evaluation: z.literal(false),
  fixture: z.string(),
});
const manifestFile = process.env['STAGE13A_SCENARIO_MANIFEST'];
const scenario = manifestFile
  ? scenarioSchema.parse(JSON.parse(readFileSync(manifestFile, 'utf8')))
  : null;
const taskId = scenario?.task_id ?? 'unconfigured';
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

test('current stale evidence and exact historical origin remain distinguishable', async ({
  page,
}) => {
  test.setTimeout(120_000);
  const source = await initialSource(page);
  await captureInitialHistory(page, source);
});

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
  const violation = currentViolation(journal);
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
      await expect(full.getByRole('row').filter({ has: page.getByRole('button') })).toHaveCount(
        journal.results.length,
      );
      await activate(
        page,
        page.getByText(`Полный журнал проверок (${journal.results.length})`, { exact: true }),
      );
      await expect(full).toBeHidden();
      expect(new URL(page.url()).searchParams.has('journal')).toBe(false);
      await activate(
        page,
        page.getByText(`Полный журнал проверок (${journal.results.length})`, { exact: true }),
      );
      await expect(full).toBeVisible();
      await page.getByRole('combobox', { name: 'Результат', exact: true }).selectOption('passed');
      expect(new URL(page.url()).searchParams.get('journal')).toBe('1');
      await expect(full.getByRole('row').filter({ has: page.getByRole('button') })).toHaveCount(
        journal.results.filter((row) => row.outcome === 'passed').length,
      );
      await page.getByRole('combobox', { name: 'Результат', exact: true }).selectOption('all');
      if (width === 390)
        await full
          .getByRole('row')
          .filter({ has: page.getByRole('button') })
          .first()
          .scrollIntoViewIfNeeded();
      else await full.scrollIntoViewIfNeeded();
      await verifyLayout(page, width);
      await capture(page, `full-journal-${width}-${theme}`);
      if (width === 390) {
        await full
          .getByRole('row')
          .filter({ has: page.getByRole('button') })
          .last()
          .scrollIntoViewIfNeeded();
        await capture(page, `full-journal-end-${width}-${theme}`);
      }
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
  const expected = preparedScenario().source;
  const choice = choices.find((item) => JSON.stringify(item.source) === JSON.stringify(expected));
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
  await verifyCheckSource(page, row);
  const modelLink = dialog.getByRole('link', { name: subject.name, exact: true });
  const href = await modelLink.getAttribute('href');
  if (!href) throw new Error('Pinned model link is missing');
  expect(JSON.parse(new URL(href, page.url()).searchParams.get('snapshot')!) as unknown).toEqual(
    row.evaluated_source,
  );
  await modelLink.click();
  await expect(page.getByRole('region', { name: 'Модель и схемы', exact: true })).toBeVisible();
  await verifyPinnedModel(page, row);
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
  expect(new URL(page.url()).searchParams.get('checkRun')).toBe(row.run_id);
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
  await verifyGeneratedFix(page, row);
}

function checkAddress(
  source: Journal['source'],
  runId?: string,
  extra: Record<string, string> = {},
) {
  return `${root}/checks?${new URLSearchParams({ snapshot: JSON.stringify(source), ...(runId ? { checkRun: runId } : {}), ...extra }).toString()}`;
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

test('opens a violation on its pinned source and model and reviews a bound fix without rebasing', async ({
  page,
}) => {
  test.setTimeout(90_000);
  const source = await initialSource(page);
  const before = await draftState(page);
  const violation = currentViolation(await readJournal(page, source));
  await page.setViewportSize({ width: 390, height: 900 });
  await page.goto(checkAddress(source));
  await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption('dark');
  await verifyPinnedNavigation(page, violation);
  await verifyFixForm(page, violation);
  expect(await draftState(page)).toEqual(before);
});

test('persists explicit human scope and server identity independently from formal violations and open analysis risk', async ({
  page,
}) => {
  test.setTimeout(120_000);
  const source = await initialSource(page);
  const before = await draftState(page);
  const journal = await readJournal(page, source);
  const prepared = preparedScenario();
  const requirement = journal.requirements.find(
    (entry) => entry.id === prepared.manual_requirement_id,
  );
  const model = zModelData.parse(
    await (await page.request.post(`/api${root}/model-data`, { data: source })).json(),
  );
  const flow = model.flows.find((entry) => entry.id === prepared.flow_id);
  const object = journal.available_subjects.find(
    (subject) => subject.kind === 'object' && subject.id === flow?.target.id,
  );
  const relationship = journal.available_subjects.find(
    (subject) => subject.kind === 'relationship' && subject.id === prepared.flow_id,
  );
  const evidence = journal.available_evidence_sources[0];
  if (!requirement || !object || !relationship || !evidence)
    throw new Error(
      'Prepared journal requires a manual requirement, object, relationship and verified source',
    );
  const subjects = [object, relationship];
  const basis =
    'Учебный инженерный сценарий: архитектор явно выбрал область покрытия и источник. Качество реальной модели не оценивалось.';
  await page.goto(checkAddress(source, undefined, { coverage: requirement.id }));
  const dialog = page.getByRole('dialog', { name: 'Ручное покрытие требования', exact: true });
  const save = dialog.getByRole('button', { name: 'Сохранить ручное покрытие', exact: true });
  await expect(save).toBeDisabled();
  await dialog.getByRole('textbox', { name: 'Основание подтверждения', exact: true }).fill(basis);
  for (const subject of subjects)
    await dialog.getByRole('checkbox', { name: subjectLabel(subject), exact: true }).check();
  await dialog.getByRole('checkbox', { name: sourceLabel(evidence), exact: true }).check();
  await expect(save).toBeDisabled();
  await captureEvidenceLayouts(
    page,
    dialog,
    page
      .getByRole('article', {
        name: `${requirement.code ?? 'Требование'} · ${requirement.text}`,
        exact: true,
      })
      .getByRole('button', { name: 'Указать ручное покрытие', exact: true }),
    'manual-coverage',
  );
  const confirmation = dialog.getByRole('checkbox', {
    name: /Подтверждаю покрытие этого требования/,
  });
  await confirmation.focus();
  await page.keyboard.press('Space');
  await expect(confirmation).toBeChecked();
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith(`${api}/manual-coverage`) && response.request().method() === 'POST',
  );
  await save.click();
  const response = await responsePromise;
  expect(response.ok()).toBe(true);
  const command = zConfirmManualCoverage.parse(response.request().postDataJSON());
  const record = zManualCoverageView.parse(await response.json());
  expect(command).toMatchObject({
    source,
    requirement: { id: requirement.id, revision: requirement.revision },
    basis,
    source_ids: [evidence.pin.id],
    confirm_coverage: true,
  });
  expect(command.subjects).toHaveLength(2);
  expect(command.subjects).toEqual(
    expect.arrayContaining(subjects.map(({ kind, id, revision }) => ({ kind, id, revision }))),
  );
  expect(command).not.toHaveProperty('actor_id');
  expect(record.actor_name.trim()).not.toBe('');
  expect(record.created_at).not.toBe('');
  expect(record.status).toBe('human_confirmed');
  await expect(dialog.getByRole('status')).toContainText(record.actor_name);
  await page.keyboard.press('Escape');
  await page.reload();
  await expect(page.getByText(basis, { exact: true }).first()).toBeVisible();
  const saved = await readJournal(page, source);
  expect(saved.manual_coverage.find((item) => item.id === record.id)).toEqual(record);
  expect(saved.results.filter((item) => item.outcome === 'violation')).toEqual(
    journal.results.filter((item) => item.outcome === 'violation'),
  );
  expect(saved.risks).toEqual(journal.risks);
  expect(saved.risk_verifications).toEqual(journal.risk_verifications);
  expect(await draftState(page)).toEqual(before);
  await page
    .getByRole('region', { name: 'Сохранённое решение человека', exact: true })
    .filter({ hasText: basis })
    .last()
    .scrollIntoViewIfNeeded();
  await capture(page, 'saved-human-coverage');
  await writeFile(
    resolve(output, 'manual-coverage.json'),
    JSON.stringify(
      { scenario: 'synthetic_explicit_human_coverage', semantic_model_evaluation: false, record },
      null,
      2,
    ),
  );
});

test('pins an uploaded engineering protocol for separate human risk verification without rewriting the accepted risk', async ({
  page,
}) => {
  test.setTimeout(120_000);
  const protocolVersion = preparedScenario().protocol_version_id;
  const source = await initialSource(page);
  const before = await draftState(page);
  const journal = await readJournal(page, source);
  const risk = journal.risks.find(
    (item) => item.id === preparedScenario().risk.id && item.status === 'open',
  );
  const subject = journal.available_subjects.find(
    (item) => item.kind === 'relationship' && item.id === preparedScenario().flow_id,
  );
  if (!risk || !subject)
    throw new Error(
      'Prepared engineering scenario requires an open analysis risk and a relationship scope',
    );
  const version = zDocumentVersionView.parse(
    await (await page.request.get(`/api${root}/document-versions/${protocolVersion}`)).json(),
  );
  await page.goto(checkAddress(source, undefined, { riskVerification: risk.id }));
  const dialog = page.getByRole('dialog', { name: 'Проверка допущения по протоколу', exact: true });
  await dialog
    .getByRole('combobox', { name: 'Документ с основанием', exact: true })
    .selectOption(version.file_id);
  await dialog
    .getByRole('combobox', { name: 'Версия протокола', exact: true })
    .selectOption(version.version_id);
  const protocolResponse = await page.request.get(
    `${api}/evidence-sources?version_id=${protocolVersion}`,
  );
  expect(protocolResponse.ok()).toBe(true);
  const basis =
    'Учебный инженерный протокол проверен человеком. Это synthetic measurement demo, без утверждения о фактическом измерении N01 реального примера.';
  await dialog.getByRole('textbox', { name: 'Основание подтверждения', exact: true }).fill(basis);
  await dialog.getByRole('checkbox', { name: subjectLabel(subject), exact: true }).check();
  await dialog
    .getByRole('checkbox', { name: new RegExp(escapePattern(version.original_name)) })
    .first()
    .check();
  const save = dialog.getByRole('button', { name: 'Сохранить проверку допущения', exact: true });
  await expect(save).toBeDisabled();
  await captureEvidenceLayouts(
    page,
    dialog,
    page
      .getByRole('article', {
        name: `Риск допущения ${journal.risks.indexOf(risk) + 1}`,
        exact: true,
      })
      .getByRole('button', { name: 'Проверить допущение по протоколу', exact: true }),
    'risk-verification',
  );
  const confirmation = dialog.getByRole('checkbox', {
    name: /Подтверждаю проверку этого допущения/,
  });
  await confirmation.focus();
  await page.keyboard.press('Space');
  await expect(confirmation).toBeChecked();
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith(`${api}/risk-verifications`) &&
      response.request().method() === 'POST',
  );
  await save.click();
  const response = await responsePromise;
  expect(response.ok()).toBe(true);
  const command = zConfirmRiskVerification.parse(response.request().postDataJSON());
  const record = zRiskVerificationView.parse(await response.json());
  expect(command.source).toEqual(source);
  expect(command.risk).toEqual({
    id: risk.id,
    decision_id: risk.decision_id,
    analysis_run_id: risk.analysis_run_id,
    cycle: risk.cycle,
    analysis_digest: risk.analysis_digest,
  });
  expect(command.evidence.subjects).toEqual([
    { kind: subject.kind, id: subject.id, revision: subject.revision },
  ]);
  expect(command.evidence.source_pins).toHaveLength(1);
  expect(command.evidence.source_pins[0]).toMatchObject({
    version_id: version.version_id,
    document_id: version.file_id,
    sha256: version.sha256,
  });
  expect(command).not.toHaveProperty('actor_id');
  expect(record.status).toBe('human_verified');
  await expect(dialog.getByRole('status')).toContainText(record.evidence.actor_name);
  await page.keyboard.press('Escape');
  await page.reload();
  const saved = await readJournal(page, source);
  expect(saved.risk_verifications.find((item) => item.id === record.id)).toEqual(record);
  expect(saved.risks).toEqual(journal.risks);
  expect(saved.manual_coverage).toEqual(journal.manual_coverage);
  await expect(page.getByText('В принятом анализе: Открыт').first()).toBeVisible();
  await expect(page.getByText(basis, { exact: true }).first()).toBeVisible();
  expect(await draftState(page)).toEqual(before);
  await page
    .getByRole('region', { name: 'Сохранённое решение человека', exact: true })
    .filter({ hasText: basis })
    .last()
    .scrollIntoViewIfNeeded();
  await capture(page, 'separate-human-risk-verification');
  await writeFile(
    resolve(output, 'risk-verification.json'),
    JSON.stringify(
      {
        scenario: 'synthetic_engineering_protocol',
        real_product_measurement: false,
        record,
        original_risk: risk,
      },
      null,
      2,
    ),
  );
});

async function readJournal(page: Page, source: Journal['source']) {
  const response = await page.request.post(`${api}/journal`, { data: { source } });
  expect(response.ok()).toBe(true);
  return zCheckJournal.parse(await response.json());
}

function subjectLabel(subject: Journal['available_subjects'][number]) {
  return `${subject.kind === 'object' ? 'Объект' : 'Связь'} · ${subject.name} · редакция ${subject.revision}`;
}

function sourceLabel(source: Journal['available_evidence_sources'][number]) {
  return `${source.pin.original_name ?? source.source.locator} · ${source.source.locator}`;
}

function escapePattern(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

async function verifyCheckSource(page: Page, row: Check) {
  const proof = row.sources.find((source) => source.view_url);
  const pin = row.source_pins.find((source) => source.id === proof?.id);
  if (!proof?.view_url || !pin?.version_id)
    throw new Error('The synthetic scenario requires a real uploaded source pin');
  const popup = await page.context().newPage();
  await popup.setViewportSize({ width: 390, height: 900 });
  await popup.goto(
    new URL(
      proof.view_url.startsWith('/tasks/') ? proof.view_url : `${root}${proof.view_url}`,
      page.url(),
    ).toString(),
  );
  await expect(popup.getByRole('link', { name: 'Скачать оригинал', exact: true })).toHaveAttribute(
    'href',
    `/api${root}/document-versions/${pin.version_id}/content`,
  );
  expect(new URL(popup.url()).searchParams.get('version')).toBe(pin.version_id);
  if (pin.fragment_id)
    await expect(popup.locator(`[id="source-fragment-${pin.fragment_id}"]`)).toBeVisible();
  await capture(popup, 'pinned-real-uploaded-source-390-dark');
  await popup.close();
}

async function captureEvidenceLayouts(page: Page, dialog: Locator, open: Locator, prefix: string) {
  await mkdir(output, { recursive: true });
  await page.keyboard.press('Escape');
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await activate(page, open);
      await expect(dialog).toBeVisible();
      await expect(dialog.getByRole('button', { name: /^Сохранить/ })).toBeDisabled();
      await verifyLayout(page, width);
      await capture(page, `${prefix}-${width}-${theme}`);
      const confirmation = dialog.getByRole('checkbox', { name: /^Подтверждаю/ });
      await expect(confirmation).not.toBeChecked();
      await confirmation.focus();
      await capture(page, `${prefix}-confirmation-${width}-${theme}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      await page.keyboard.press('Escape');
      await expect(dialog).toBeHidden();
    }
  }
  await activate(page, open);
  await expect(dialog).toBeVisible();
}

async function verifyGeneratedFix(page: Page, row: Check) {
  const source = row.evaluated_source;
  if (source.kind !== 'draft') throw new Error('A correction requires the exact current draft');
  const chatId = new URL(page.url()).pathname.split('/').at(-1)!;
  await page
    .getByRole('checkbox', {
      name: 'Использовать как основание для этого предложения',
      exact: true,
    })
    .check();
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/api${root}/chats/${chatId}/proposals`) &&
      response.request().method() === 'POST',
  );
  await activate(page, page.getByRole('button', { name: 'Получить предложение', exact: true }));
  const response = await responsePromise;
  expect(response.status()).toBe(202);
  const command = zStartProposal.parse(response.request().postDataJSON());
  expect(command).toMatchObject({
    expected_version: source.version,
    expected_digest: source.digest,
    requirement_id: row.fix_context.requirement?.id,
    requirement_revision: row.fix_context.requirement?.revision,
    view_id: row.fix_context.view_id,
    design_scope: row.fix_context.design_scope,
    data_subject_id:
      row.fix_context.design_scope === 'data_flows' ? row.fix_context.subject_id : null,
    interaction_subject_id:
      row.fix_context.design_scope === 'interactions' ? row.fix_context.subject_id : null,
  });
  const receipt = zProposalReceipt.parse(await response.json());
  const endpoint = `/api${root}/proposals/${receipt.proposal_id}`;
  await expect
    .poll(async () => zProposalView.parse(await (await page.request.get(endpoint)).json()).status, {
      timeout: 30_000,
    })
    .not.toBe('running');
  const proposal = zProposalView.parse(await (await page.request.get(endpoint)).json());
  expect(proposal.status, `Proposal diagnostics: ${proposal.diagnostics.join(', ')}`).toBe('ready');
  expect(proposal).toMatchObject({
    base_version: source.version,
    base_digest: source.digest,
    requirement: row.fix_context.requirement,
    view_id: row.fix_context.view_id,
    design_scope: row.fix_context.design_scope,
    data_subject_id:
      row.fix_context.design_scope === 'data_flows' ? row.fix_context.subject_id : null,
    interaction_subject_id:
      row.fix_context.design_scope === 'interactions' ? row.fix_context.subject_id : null,
  });
  expect(proposal.diff.length).toBeGreaterThan(0);
  expect(
    proposal.diff.some(
      (change) => change.after?.includes('06:15') && change.before !== change.after,
    ),
  ).toBe(true);
  await page.goto(`${root}/proposals/${receipt.proposal_id}`);
  const card = page.getByRole('article', { name: 'Предложение изменения модели', exact: true });
  await expect(card.getByRole('status')).toHaveText('Готово к рассмотрению');
  await card.scrollIntoViewIfNeeded();
  await capture(page, 'saved-bound-fix-review-390-dark');
  await card.getByRole('button', { name: 'Отклонить', exact: true }).click();
  await card
    .getByRole('textbox', { name: 'Причина отклонения', exact: true })
    .fill(
      'Учебный инженерный сценарий: diff рассмотрен на закреплённом основании, изменение не принимается автоматически.',
    );
  await card.getByRole('button', { name: 'Подтвердить отклонение', exact: true }).click();
  await expect(card.getByRole('status').filter({ hasText: /^Отклонено$/ })).toBeVisible();
  expect(zProposalView.parse(await (await page.request.get(endpoint)).json()).status).toBe(
    'rejected',
  );
}

async function verifyPinnedModel(page: Page, row: Check) {
  const viewId = new URL(page.url()).searchParams.get('view');
  if (!viewId) throw new Error('The check subject must name an actual model view');
  const rendered = zModelView.parse(
    await (
      await page.request.post(`/api${root}/model-view`, {
        data: { source: row.evaluated_source, view_id: viewId },
      })
    ).json(),
  );
  expect(rendered.source).toEqual(row.evaluated_source);
  const svg = await page.evaluate((text) => {
    const document = new DOMParser().parseFromString(text, 'image/svg+xml');
    return {
      root: document.documentElement.localName,
      namespace: document.documentElement.namespaceURI,
      errors: document.querySelectorAll('parsererror').length,
    };
  }, rendered.svg);
  expect(svg).toEqual({ root: 'svg', namespace: 'http://www.w3.org/2000/svg', errors: 0 });
  await expect
    .poll(() =>
      page
        .getByRole('img', { name: rendered.projection.view_name, exact: true })
        .evaluate((element: HTMLImageElement) => element.naturalWidth),
    )
    .toBeGreaterThan(0);
  await verifyLayout(page, 390);
  await capture(page, 'pinned-model-subject-390-dark');
}

function preparedScenario() {
  if (!scenario)
    throw new Error('Set STAGE13A_SCENARIO_MANIFEST to the public synthetic runtime manifest');
  return scenario;
}

async function captureInitialHistory(page: Page, source: Journal['source']) {
  const prepared = preparedScenario();
  const current = await readJournal(page, source);
  expect(current.is_current_snapshot).toBe(true);
  expect(current.run_required).toBe(true);
  const inherited = current.results.find(
    (row) =>
      row.freshness === 'stale' &&
      row.run_id === prepared.historical_run_id &&
      row.category === 'declared_rule' &&
      row.outcome === 'violation' &&
      row.fix_context.subject_id === prepared.flow_id,
  );
  const coverage = current.manual_coverage.find((record) => record.freshness === 'stale');
  if (!inherited || !coverage)
    throw new Error(
      'Prepared V3 requires inherited stale results and a stale manual decision from V2',
    );
  const oldResponse = await page.request.post(`${api}/journal`, {
    data: { source: prepared.historical_source, run_id: prepared.historical_run_id },
  });
  expect(oldResponse.ok()).toBe(true);
  const historical = zCheckJournal.parse(await oldResponse.json());
  expect(historical.is_current_snapshot).toBe(false);
  const row = historical.results.find((entry) => entry.id === inherited.id);
  if (!row) throw new Error('The inherited row must remain available on its exact original run');
  expect(row.run_id).toBe(prepared.historical_run_id);
  expect(row.evaluated_source).toEqual(prepared.historical_source);
  expect(row.fix_context.eligible).toBe(false);
  await mkdir(output, { recursive: true });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.goto(checkAddress(source, undefined, { journal: '1' }));
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await expect(
        page.getByText(
          'Полный результат для плана этой редакции ещё не получен. Запустите формальные проверки.',
          { exact: true },
        ),
      ).toBeVisible();
      await verifyLayout(page, width);
      await capture(page, `current-stale-plan-${width}-${theme}`);
      const decision = page
        .getByRole('region', { name: 'Сохранённое решение человека', exact: true })
        .filter({ hasText: coverage.basis })
        .first();
      await expect(decision.getByText('Основание устарело', { exact: true })).toBeVisible();
      await decision.scrollIntoViewIfNeeded();
      await capture(page, `current-stale-manual-${width}-${theme}`);
      await page
        .getByRole('combobox', { name: 'История запусков', exact: true })
        .selectOption(prepared.historical_run_id);
      await expect(page.getByText(/Вы просматриваете историческую редакцию/)).toBeVisible();
      expect(new URL(page.url()).searchParams.get('checkRun')).toBe(prepared.historical_run_id);
      expect(JSON.parse(new URL(page.url()).searchParams.get('snapshot')!) as unknown).toEqual(
        prepared.historical_source,
      );
      const full = page.getByRole('region', {
        name: 'Полный журнал формальных проверок',
        exact: true,
      });
      await activate(page, full.getByRole('button', { name: row.title, exact: true }));
      const dialog = page.getByRole('dialog', { name: row.title, exact: true });
      await expect(
        dialog.getByRole('button', { name: 'Подготовить исправление', exact: true }),
      ).toBeDisabled();
      await verifyLayout(page, width);
      await capture(page, `historical-origin-check-${width}-${theme}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      await page.keyboard.press('Escape');
    }
  }
  await writeFile(
    resolve(output, 'history.json'),
    JSON.stringify(
      {
        scenario: prepared.fixture,
        semantic_model_evaluation: false,
        current_source: source,
        historical_source: prepared.historical_source,
        origin_run_id: prepared.historical_run_id,
        inherited_check_id: row.id,
        old_manual_decision: coverage,
      },
      null,
      2,
    ),
  );
}

function currentViolation(journal: Journal): Check {
  const prepared = preparedScenario();
  const row = journal.results.find(
    (entry) =>
      entry.category === 'declared_rule' &&
      entry.outcome === 'violation' &&
      entry.fix_context.subject_id === prepared.flow_id &&
      entry.fix_context.requirement?.id === prepared.proposal_requirement_id,
  );
  if (!row || !row.fix_context.eligible)
    throw new Error(
      'Synthetic oracle requires a completed current run and an actionable OUTPUT deadline violation',
    );
  expect(row.fix_context.design_scope).toBe('data_flows');
  expect(row.fix_context.view_id).toBe(prepared.view_id);
  expect(row.evaluated_source).toEqual(prepared.source);
  return row;
}

test('retries an unavailable pinned snapshot without substituting current results', async ({
  page,
}) => {
  const source = await initialSource(page);
  if (source.kind !== 'draft') throw new Error('The engineering scenario requires a draft source');
  const unavailable = { ...source, version: 999_999 };
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.goto(checkAddress(unavailable));
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      const alert = page.getByRole('alert');
      await expect(alert).toContainText('Проверка или снимок недоступны в этой задаче');
      await expect(
        page.getByRole('heading', { name: 'Проверка выбранной редакции', exact: true }),
      ).toHaveCount(0);
      const repeated = page.waitForRequest(
        (request) => request.url().endsWith(`${api}/journal`) && request.method() === 'POST',
      );
      await alert.getByRole('button', { name: 'Повторить', exact: true }).click();
      expect((await repeated).postDataJSON() as unknown).toMatchObject({ source: unavailable });
      await expect(page.getByRole('alert')).toContainText('Текущая редакция не подставляется');
      await verifyLayout(page, width);
      await capture(page, `unavailable-snapshot-${width}-${theme}`);
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    }
  }
});
