import { createHash, randomUUID } from 'node:crypto';
import { writeFile } from 'node:fs/promises';
import { expect, test, type Page } from '@playwright/test';
import { z } from 'zod';
import {
  zDraftView,
  zProjectSummary,
  zProposalReceipt,
  zProposalView,
  zPublishDraft,
  zPublicationResult,
  zRepositoryHistory,
  zTaskBinding,
} from '../src/shared/api/generated/zod.gen';

const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use({
  screenshot: 'off',
  trace: 'off',
  ...(executablePath ? { launchOptions: { executablePath } } : {}),
});
test.skip(
  process.env['DESIGN_ENTRY_DISPOSABLE_RUNTIME'] !== '1',
  'Requires a disposable real PostgreSQL/Git/fake-LLM runtime with repository infrastructure prepared.',
);
const brd =
  'Система должна сохранять поступившие платёжные поручения для последующей сверки. Архив поручений хранит исходный номер, дату поступления, сумму и получателя каждого платежа, чтобы архитектор мог проверить полноту обработки после восстановления связи и сопоставить повторно поступившие документы с уже сохранёнными поручениями без потери исходных реквизитов.';
type Task = z.infer<typeof zTaskBinding>;
type Draft = z.infer<typeof zDraftView>;
type Publish = z.infer<typeof zPublishDraft>;
type Published = z.infer<typeof zPublicationResult>;

async function createTask(page: Page): Promise<Task> {
  const projectsResponse = await page.request.get('/api/projects');
  expect(projectsResponse.ok()).toBe(true);
  const projects = z.array(zProjectSummary).parse(await projectsResponse.json());
  const project = projects[0];
  if (!project) throw new Error('Prepare repository infrastructure before the scenario');
  const response = await page.request.post(`/api/projects/${project.project_id}/tasks`, {
    data: { operation_id: randomUUID(), title: 'Свой BRD → принятая редакция → публикация' },
  });
  expect(response.status()).toBe(201);
  return zTaskBinding.parse(await response.json());
}
async function importOwnBrd(page: Page, task: Task): Promise<Draft> {
  await page.goto(`/tasks/${task.task_id}/documents`);
  await page.getByLabel('Новый документ', { exact: true }).setInputFiles({
    name: 'publication-brd.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from(brd),
  });
  await page.getByRole('button', { name: 'Загрузить документ', exact: true }).click();
  await page.getByRole('checkbox', { name: 'Выбрать последнюю версию publication-brd.md' }).check();
  await page.getByRole('button', { name: 'Извлечь требования', exact: true }).click();
  const entry = page.getByRole('link', { name: 'Перейти к проектированию' });
  await expect(entry).toBeVisible({ timeout: 90_000 });
  await entry.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('checkbox', { name: /Использовать анализ/ })).toHaveCount(0);
  const imported = page.waitForResponse(
    (response) =>
      response.url().endsWith('/import-analysis') && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Подготовить черновик', exact: true }).click();
  const response = await imported;
  expect(response.status()).toBe(200);
  const basis = zDraftView.parse(await response.json());
  expect(basis.model?.requirements[0]?.original_text).toBe(brd);
  return basis;
}
async function importCatalog(page: Page, basis: Draft): Promise<Draft> {
  const system = randomUUID();
  const component = randomUUID();
  const catalog = {
    objects: [
      { id: system, name: 'Платёжная система', kind: 'system' },
      {
        id: component,
        name: 'Архив поручений',
        kind: 'component',
        owner_id: system,
        attributes: [{ name: 'responsibility', value: brd }],
      },
    ],
  };
  await page.getByText('Импортировать готовый каталог JSON').click();
  await page.getByLabel('Файл каталога JSON').setInputFiles({
    name: 'publication-catalog.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(catalog)),
  });
  await page.getByRole('checkbox', { name: /Архив поручений/ }).uncheck();
  await page.getByRole('textbox', { name: 'Название первого вида' }).fill('Поручения и архив');
  const saved = page.waitForResponse(
    (response) =>
      response.url().endsWith('/import-catalog') && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Проверить и сохранить каталог с видом' }).click();
  const response = await saved;
  expect(response.status()).toBe(200);
  const draft = zDraftView.parse(await response.json());
  expect(draft.version).toBe(basis.version + 1);
  return draft;
}
async function acceptProposal(page: Page, root: string, draft: Draft) {
  const requirement = draft.model?.requirements[0]?.id;
  const view = draft.model?.views[0]?.id;
  if (!requirement || !view)
    throw new Error('The imported own catalogue must expose a requirement and named view');
  await page.getByText('Изменить отдельный элемент модели', { exact: true }).press('Enter');
  await page.getByRole('button', { name: 'Новое обсуждение проектирования' }).click();
  await page
    .getByRole('textbox', { name: 'Запрос изменения', exact: true })
    .fill(
      'Назначить сохранение поручений архиву, сравнить отдельный компонент и стоимость сопровождения.',
    );
  await page.getByRole('combobox', { name: 'Требование', exact: true }).selectOption(requirement);
  await page.getByRole('combobox', { name: 'Логический вид', exact: true }).selectOption(view);
  await page
    .getByRole('checkbox', { name: 'Использовать как основание для этого предложения' })
    .check();
  const started = page.waitForResponse(
    (response) =>
      response.url().startsWith(new URL(root, page.url()).toString()) &&
      response.url().endsWith('/proposals') &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Получить предложение', exact: true }).click();
  const start = await started;
  expect(start.status()).toBe(202);
  const receipt = zProposalReceipt.parse(await start.json());
  await expect
    .poll(
      async () =>
        zProposalView.parse(
          await (await page.request.get(`${root}/proposals/${receipt.proposal_id}`)).json(),
        ).status,
      { timeout: 30_000 },
    )
    .toBe('ready');
  await page.getByRole('link', { name: 'Открыть предложение', exact: true }).click();
  const accepted = page.waitForResponse(
    (response) => response.url().endsWith('/accept') && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Принять в черновик', exact: true }).click();
  const response = await accepted;
  expect(response.status()).toBe(200);
  const result = zProposalView.parse(await response.json());
  expect(result.accepted_version).toBe(draft.version + 1);
  await expect(page.getByText('Принято в черновик', { exact: true })).toBeVisible();
  return result;
}
async function publishWithLostResponse(page: Page, root: string, version: number) {
  const commands: Publish[] = [];
  const receipts: Published[] = [];
  let readOperation = false;
  const publicationUrl = `**${root}/architecture/publications`;
  const operationUrl = `**${root}/architecture/operations/*`;
  await page.route(operationUrl, async (route) => {
    if (readOperation) await route.continue();
    else await route.abort('failed');
  });
  await page.route(publicationUrl, async (route) => {
    commands.push(zPublishDraft.parse(route.request().postDataJSON()));
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    receipts.push(zPublicationResult.parse(await response.json()));
    await route.abort('failed');
  });
  await page
    .getByRole('textbox', { name: 'Причина публикации', exact: true })
    .fill('Фиксируем принятое назначение ответственности из собственного BRD.');
  await page
    .getByRole('checkbox', {
      name: `Я рассмотрел изменения черновика №${version} и последствия публикации`,
      exact: true,
    })
    .check();
  const publish = page.getByRole('button', { name: 'Опубликовать редакцию', exact: true });
  await publish.focus();
  await page.keyboard.press('Enter');
  await expect.poll(() => receipts.length).toBe(1);
  await page.reload();
  const retry = page.getByRole('button', { name: 'Проверить / повторить публикацию', exact: true });
  await expect(retry).toBeEnabled();
  readOperation = true;
  await retry.focus();
  await page.keyboard.press('Enter');
  const command = commands[0];
  const receipt = receipts[0];
  if (!command || !receipt) throw new Error('The original durable publication must be captured');
  await expect(
    page.getByText(`Подтверждена публикация №${version} в рабочей ветке.`, { exact: true }),
  ).toBeVisible();
  const publication = page.getByRole('region', {
    name: 'Публикация рабочей редакции',
    exact: true,
  });
  const details = publication.getByText('Технические сведения публикации', { exact: true });
  await expect(publication.getByText(receipt.commit_sha, { exact: true })).toBeHidden();
  await details.focus();
  await page.keyboard.press('Enter');
  await expect(publication.getByText(receipt.commit_sha, { exact: true })).toBeVisible();
  expect(commands).toHaveLength(1);
  expect(command.draft_version).toBe(version);
  const replay = await page.request.post(`${root}/architecture/publications`, { data: command });
  expect(replay.status()).toBe(200);
  expect(await replay.json()).toEqual(receipt);
  await page.unroute(publicationUrl);
  await page.unroute(operationUrl);
  return { command, receipt };
}

test('own BRD accept opens task publication and recovers the original Git write after a lost response', async ({
  page,
}, info) => {
  test.setTimeout(180_000);
  const task = await createTask(page);
  const root = `/api/tasks/${task.task_id}`;
  const basis = await importOwnBrd(page, task);
  const catalog = await importCatalog(page, basis);
  const accepted = await acceptProposal(page, root, catalog);
  const before = zRepositoryHistory.parse(
    await (await page.request.get(`${root}/architecture/history`)).json(),
  );
  expect(before.status.draft_version).toBe(accepted.accepted_version);
  expect(before.status.observed_head).toBe(task.head_sha);
  expect(before.observed_main_head).toBe(task.base_main_sha);
  expect(before.publications).toHaveLength(0);
  const publicationLink = page.getByRole('link', {
    name: 'Публикации и история задачи',
    exact: true,
  });
  await expect(publicationLink).toHaveAttribute(
    'href',
    `/tasks/${task.task_id}/repository#publication`,
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await publicationLink.focus();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(new RegExp(`/tasks/${task.task_id}/repository#publication$`));
  await expect(
    page.getByRole('combobox', { name: 'Кандидат на публикацию', exact: true }),
  ).toHaveValue(String(accepted.accepted_version));
  const publicationPanel = page.getByRole('region', {
    name: 'Публикация рабочей редакции',
    exact: true,
  });
  await expect(publicationPanel).toBeFocused();
  const panelBounds = await publicationPanel.boundingBox();
  if (!panelBounds) throw new Error('Publication deep link must reveal its form');
  expect(panelBounds.y).toBeGreaterThanOrEqual(0);
  expect(panelBounds.y).toBeLessThan(200);
  await expect(
    page.getByRole('button', { name: 'Опубликовать редакцию', exact: true }),
  ).toBeInViewport({ ratio: 1 });
  if (accepted.accepted_version === null)
    throw new Error('Accept must preserve an immutable draft version');
  const publication = await publishWithLostResponse(page, root, accepted.accepted_version);
  expect(publication.command.expected_head).toBe(before.status.observed_head);
  const after = zRepositoryHistory.parse(
    await (await page.request.get(`${root}/architecture/history`)).json(),
  );
  expect(after.observed_main_head).toBe(before.observed_main_head);
  expect(after.status.observed_head).toBe(publication.receipt.commit_sha);
  expect(after.publications).toHaveLength(1);
  expect(after.publications[0]?.operation.operation_id).toBe(publication.command.operation_id);
  expect(after.publications[0]?.reason).toBe(publication.command.reason);
  const acceptedDraft = zDraftView.parse(
    await (
      await page.request.get(`${root}/architecture-draft/revisions/${accepted.accepted_version}`)
    ).json(),
  );
  expect(
    createHash('sha256')
      .update(acceptedDraft.canonical_json ?? '')
      .digest('hex'),
  ).toBe(accepted.accepted_digest);
  await page.getByRole('button', { name: `Черновик №${catalog.version}`, exact: true }).click();
  await expect(
    page.getByRole('textbox', { name: `Содержимое draft-${catalog.version}.json`, exact: true }),
  ).toContainText(brd);
  await page
    .getByRole('button', { name: `Открыть снимок №${accepted.accepted_version}`, exact: true })
    .click();
  await page.getByRole('button', { name: 'model.json', exact: true }).click();
  await expect(
    page.getByRole('textbox', { name: 'Содержимое model.json', exact: true }),
  ).toHaveAttribute('readonly', '');
  const evidence = info.outputPath('own-brd-publication.json');
  await writeFile(
    evidence,
    JSON.stringify(
      {
        task,
        basis_version: basis.version,
        catalog_version: catalog.version,
        accepted_version: accepted.accepted_version,
        accepted_digest: accepted.accepted_digest,
        before,
        publication_entry: {
          url: `/tasks/${task.task_id}/repository#publication`,
          viewport_width: 390,
          panel_y: panelBounds.y,
          action_fully_in_viewport: true,
          panel_focused: true,
        },
        publication,
        after,
      },
      null,
      2,
    ),
  );
  await info.attach('own-brd-publication.json', {
    path: evidence,
    contentType: 'application/json',
  });
});
