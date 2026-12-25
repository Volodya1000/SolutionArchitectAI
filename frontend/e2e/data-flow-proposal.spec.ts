import { randomUUID } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { z } from 'zod';
import {
  zDraftView,
  zProjectSummary,
  zTaskBinding,
  zTaskArchitectureStatus,
  zProposalView,
  zProposalReceipt,
  zStartProposal,
  zDiagramChoice,
  zModelData,
  zDiscussionView,
} from '../src/shared/api/generated/zod.gen';

const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});
const brd =
  'В учебном контуре синтетический источник передаёт справочник тестовых подразделений синтетическому загрузчику ежедневно с 08:00 до 09:00 UTC. Справочник содержит код и название подразделения. Справочник должен быть готов до обработки продаж. Данные временные и хранятся только до завершения обработки. Требуется описать отдельный набор данных и направленный поток от источника к загрузчику.';
const output = resolve(process.env['STAGE11_SCREENSHOT_DIR'] ?? '../.build/stage11-ui');
type Draft = z.infer<typeof zDraftView>;
type Proposal = z.infer<typeof zProposalView>;

test('synthetic fake-LLM workflow creates the first dataset and flow, preserves rejection and accepts one next draft without publishing', async ({
  page,
}) => {
  test.skip(
    process.env['STAGE11_SYNTHETIC_WORKFLOW'] !== '1',
    'Requires isolated runtime with the deterministic data_source/data_target fake fixture; does not evaluate real LLM semantics.',
  );
  test.setTimeout(240000);
  const setup = await prepareTask(page);
  const { taskId, sourceId, targetId, draft } = setup;
  const api = `/api/tasks/${taskId}`;
  const root = `/tasks/${taskId}`;
  await page.goto(root + '/model');
  await expect(
    page.getByRole('heading', { name: 'Синтетические потоки', exact: true }),
  ).toBeVisible();
  await page
    .getByRole('button', { name: 'Предложить изменение данных и потоков', exact: true })
    .click();
  await page.getByRole('button', { name: 'Новое обсуждение', exact: true }).click();
  await page
    .getByRole('textbox', { name: 'Запрос изменения', exact: true })
    .fill(
      'Синтетический инженерный сценарий: создать первый набор справочника и направленный поток из синтетического источника в загрузчик в окне 08:00-09:00 UTC, описать готовность.',
    );
  await page
    .getByRole('combobox', { name: 'Требование', exact: true })
    .selectOption(draft.model!.requirements[0]!.id);
  await page
    .getByRole('checkbox', { name: 'Использовать как основание для этого предложения' })
    .check();
  const starting = page.waitForResponse(
    (response) => response.request().method() === 'POST' && response.url().endsWith('/proposals'),
  );
  await page.getByRole('button', { name: 'Получить предложение', exact: true }).click();
  const response = await starting;
  expect(response.status()).toBe(202);
  const command = zStartProposal.parse(response.request().postDataJSON());
  expect(command.design_scope).toBe('data_flows');
  const receipt = zProposalReceipt.parse(await response.json());
  await page.getByRole('link', { name: 'Открыть предложение', exact: true }).click();
  const first = await ready(page, api, receipt.proposal_id);
  await page.getByText('Аргументы и альтернатива').press('Enter');
  await expect(
    page.getByRole('heading', { name: 'Альтернатива и последствия', exact: true }),
  ).toBeVisible();
  await page.getByText(`Изменения модели (${first.diff.length})`, { exact: true }).click();
  await expect(
    page.getByRole('region', { name: 'Предложенные изменения', exact: true }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Отклонить', exact: true }).click();
  await page
    .getByRole('textbox', { name: 'Причина отклонения', exact: true })
    .fill('Синтетическая проверка отклонения: модель должна остаться прежней.');
  await page.getByRole('button', { name: 'Подтвердить отклонение', exact: true }).click();
  await expect(page.getByText('Отклонено', { exact: true })).toBeVisible();
  expect(
    zDraftView.parse(await (await page.request.get(api + '/architecture-draft')).json()),
  ).toEqual(draft);
  const repeated = await page.request.post(`${api}/chats/${receipt.chat_id}/proposals`, {
    data: { ...command, operation_id: randomUUID() },
  });
  expect(repeated.status()).toBe(202);
  const secondReceipt = zProposalReceipt.parse(await repeated.json());
  const proposal = await ready(page, api, secondReceipt.proposal_id);
  await page.goto(`${root}/proposals/${proposal.proposal_id}`);
  await expect(page.getByRole('button', { name: 'Принять в черновик', exact: true })).toBeVisible();
  await mkdir(output, { recursive: true });
  await page.getByText('Аргументы и альтернатива').press('Enter');
  await captureProposal(page, proposal);
  const beforeStatus = zTaskArchitectureStatus.parse(
    await (await page.request.get(api + '/architecture')).json(),
  );
  await page.getByRole('button', { name: 'Принять в черновик', exact: true }).click();
  await expect(page.getByText('Принято в черновик', { exact: true })).toBeVisible();
  const accepted = zDraftView.parse(
    await (await page.request.get(api + '/architecture-draft')).json(),
  );
  expect(accepted.version).toBe(draft.version + 1);
  const originalIds = new Set(draft.model!.objects.map((object) => object.id));
  expect(accepted.model!.objects.filter((object) => originalIds.has(object.id))).toEqual(
    draft.model!.objects,
  );
  expect(accepted.model!.objects.filter((object) => object.kind === 'data')).toHaveLength(1);
  const flows = accepted.model!.relationships.filter(
    (relationship) => relationship.kind === 'data_flow',
  );
  expect(flows).toHaveLength(1);
  expect(flows[0]).toMatchObject({ source_id: sourceId, target_id: targetId });
  const afterStatus = zTaskArchitectureStatus.parse(
    await (await page.request.get(api + '/architecture')).json(),
  );
  expect(beforeStatus.binding.task_id).toBe(taskId);
  expect(afterStatus.binding.task_id).toBe(taskId);
  expect(afterStatus.observed_head).toBe(beforeStatus.observed_head);
  const choices = z
    .array(zDiagramChoice)
    .parse(await (await page.request.get(api + '/diagram-sources')).json());
  const source = choices.find(
    (item) => item.source.kind === 'draft' && item.source.version === accepted.version,
  )!.source;
  const data = zModelData.parse(
    await (await page.request.post(api + '/model-data', { data: source })).json(),
  );
  expect(data.flows).toHaveLength(1);
  expect(data.flows[0]?.transfer_window).toBe('08:00-09:00');
  const query = new URLSearchParams({
    snapshot: JSON.stringify(source),
    view: draft.model!.views[0]!.id,
    tab: 'matrix',
  });
  await page.goto(`${root}/model?${query.toString()}`);
  await expect(
    page.getByRole('region', { name: 'Матрица потоков данных', exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: resolve(output, 'synthetic-fake-accepted-next-draft.png'),
    animations: 'disabled',
  });
  await verifyPinnedDiscussion(page, root, api, data);
  await writeFile(
    resolve(output, 'synthetic-fake-workflow-manifest.json'),
    JSON.stringify(
      {
        scenario: 'synthetic_fake_llm_first_data_flow',
        semantic_model_evaluation: false,
        task_id: taskId,
        first_proposal: first.proposal_id,
        rejected_draft_preserved: true,
        accepted_proposal: proposal.proposal_id,
        before_version: draft.version,
        accepted_version: accepted.version,
        published: false,
        source,
        flow: data.flows[0],
        input_brd: brd,
      },
      null,
      2,
    ),
  );
});

async function prepareTask(page: Page) {
  const projects = z
    .array(zProjectSummary)
    .parse(await (await page.request.get('/api/projects')).json());
  const created = await page.request.post(`/api/projects/${projects[0]!.project_id}/tasks`, {
    data: { operation_id: randomUUID(), title: 'Синтетический сценарий данных и потоков' },
  });
  expect(created.status()).toBe(201);
  const task = zTaskBinding.parse(await created.json());
  await page.goto(`/tasks/${task.task_id}/documents`);
  await page.getByLabel('Новый документ', { exact: true }).setInputFiles({
    name: 'synthetic-data-flow-brd.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from(brd),
  });
  await page.getByRole('button', { name: 'Загрузить документ', exact: true }).click();
  await page
    .getByRole('checkbox', { name: 'Выбрать последнюю версию synthetic-data-flow-brd.md' })
    .check();
  await page.getByRole('button', { name: 'Извлечь требования', exact: true }).click();
  await page
    .getByRole('link', { name: 'Перейти к проектированию', exact: true })
    .click({ timeout: 90000 });
  await expect(page.getByRole('checkbox', { name: /Использовать анализ/ })).toHaveCount(0);
  await page.getByRole('button', { name: 'Подготовить черновик', exact: true }).click();
  const systemId = randomUUID();
  const sourceId = randomUUID();
  const targetId = randomUUID();
  const catalog = {
    objects: [
      { id: systemId, name: 'Учебный контур', kind: 'system' },
      {
        id: sourceId,
        name: 'Синтетический источник',
        kind: 'component',
        owner_id: systemId,
        attributes: [
          { name: 'role', value: 'data_source' },
          { name: 'responsibility', value: 'Передаёт справочник в учебном контуре' },
        ],
      },
      {
        id: targetId,
        name: 'Синтетический загрузчик',
        kind: 'component',
        owner_id: systemId,
        attributes: [
          { name: 'role', value: 'data_target' },
          { name: 'responsibility', value: 'Получает справочник после готовности источника' },
        ],
      },
    ],
  };
  await page.getByText('Импортировать готовый каталог JSON').click();
  await page.getByLabel('Файл каталога JSON').setInputFiles({
    name: 'synthetic-catalog.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(catalog)),
  });
  await page
    .getByRole('textbox', { name: 'Название первого вида', exact: true })
    .fill('Синтетические потоки');
  const saving = page.waitForResponse(
    (response) =>
      response.url().endsWith('/import-catalog') && response.request().method() === 'POST',
  );
  await page
    .getByRole('button', { name: 'Проверить и сохранить каталог с видом', exact: true })
    .click();
  const saved = await saving;
  expect(saved.status()).toBe(200);
  const draft: Draft = zDraftView.parse(await saved.json());
  expect(draft.model!.objects.filter((object) => object.kind === 'data')).toEqual([]);
  expect(draft.model!.relationships).toEqual([]);
  return { taskId: task.task_id, sourceId, targetId, draft };
}

async function ready(page: Page, root: string, id: string): Promise<Proposal> {
  await expect
    .poll(
      async () =>
        zProposalView.parse(await (await page.request.get(`${root}/proposals/${id}`)).json())
          .status,
      { timeout: 45000 },
    )
    .toBe('ready');
  return zProposalView.parse(await (await page.request.get(`${root}/proposals/${id}`)).json());
}

async function captureProposal(page: Page, proposal: Proposal) {
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await expect(
        page.getByRole('heading', { name: 'Альтернатива и последствия', exact: true }),
      ).toBeVisible();
      expect(proposal.evidence).not.toEqual([]);
      expect(proposal.diff.length).toBeGreaterThan(0);
      await page
        .locator('.proposals-page')
        .evaluate((element) => element.scrollTo({ top: 0, behavior: 'instant' }));
      await page.screenshot({
        path: resolve(output, `synthetic-fake-proposal-${width}-${theme}.png`),
        animations: 'disabled',
      });
    }
  }
}

async function verifyPinnedDiscussion(
  page: Page,
  root: string,
  api: string,
  data: z.infer<typeof zModelData>,
) {
  const flow = data.flows[0]!;
  const query = new URLSearchParams({
    snapshot: JSON.stringify(data.source),
    view: flow.usages[0]!.view_id,
    tab: 'matrix',
    relation: flow.id,
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${root}/model?${query.toString()}`);
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText(flow.source.name);
  await expect(dialog).toContainText(flow.target.name);
  await expect(dialog).toContainText(flow.transfer_window!);
  await dialog.getByRole('button', { name: 'Обсудить', exact: true }).click();
  await expect(page.getByText('Обсуждение данных и потоков', { exact: true })).toBeVisible();
  const chatId = new URL(page.url()).pathname.split('/').at(-1)!;
  const subject = zDiscussionView.parse(
    await (await page.request.get(`${api}/chats/${chatId}/discussion`)).json(),
  );
  expect(subject.model_source).toEqual(data.source);
  expect(subject.model_subject_id).toBe(flow.id);
  await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption('light');
  await page.screenshot({
    path: resolve(output, 'synthetic-fake-pinned-discussion-1440-light.png'),
    animations: 'disabled',
  });
  await page
    .getByRole('link', { name: 'Вернуться к данным выбранной редакции', exact: true })
    .click();
  await expect(page.getByRole('dialog')).toContainText(flow.transfer_window!);
  expect(JSON.parse(new URL(page.url()).searchParams.get('snapshot')!) as unknown).toEqual(
    data.source,
  );
  expect(new URL(page.url()).searchParams.get('relation')).toBe(flow.id);
  await page.reload();
  await expect(page.getByRole('dialog')).toContainText(flow.transfer_window!);
}
