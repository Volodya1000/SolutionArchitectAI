import {
  cleanTask,
  uploadAndImport,
  acceptChild,
  firstDesign,
  rejectProposal,
  readyProposal,
  architectureState,
  brd,
  type Proposal,
  type Task,
} from './design-helpers';
import { randomUUID } from 'node:crypto';
import { writeFile } from 'node:fs/promises';
import { expect, test, type Page } from '@playwright/test';
import {
  zChatSnapshot,
  zDiscussionStateView,
  zDraftView,
  zProposalReceipt,
  zProposalView,
  zStartProposal,
  zModelView,
} from '../src/shared/api/generated/zod.gen';
import { z } from 'zod';

const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});
test.skip(
  process.env['DESIGN_ENTRY_DISPOSABLE_RUNTIME'] !== '1',
  'Requires a disposable runtime with only the Git repository infrastructure prepared.',
);
const viewName = 'Платежи и архив поручений';
async function importCatalog(page: Page, basis: z.infer<typeof zDraftView>) {
  const systemId = randomUUID();
  const componentId = randomUUID();
  const catalog = {
    objects: [
      { id: systemId, name: 'Платёжная система', kind: 'system' },
      {
        id: componentId,
        name: 'Архив поручений',
        kind: 'component',
        owner_id: systemId,
        attributes: [{ name: 'responsibility', value: brd }],
      },
    ],
  };
  await page.getByText('Импортировать готовый каталог JSON').click();
  await expect(page.getByRole('button', { name: 'Скачать шаблон каталога' })).toBeVisible();
  await page.getByLabel('Файл каталога JSON').setInputFiles({
    name: 'payments-catalog.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(catalog)),
  });
  await page.getByRole('checkbox', { name: /Архив поручений/ }).uncheck();
  await page.getByRole('textbox', { name: 'Название первого вида' }).fill(viewName);
  const saved = page.waitForResponse(
    (response) =>
      response.url().endsWith('/import-catalog') && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Проверить и сохранить каталог с видом' }).click();
  const response = await saved;
  expect(response.status()).toBe(200);
  const draft = zDraftView.parse(await response.json());
  expect(draft.version).toBe(basis.version + 1);
  expect(draft.model?.analysis).toEqual(basis.model?.analysis);
  expect(draft.model?.sources).toEqual(basis.model?.sources);
  expect(draft.model?.views[0]?.nodes.map((node) => node.object_id)).toEqual([systemId]);
  return { draft, catalog, componentId };
}
async function startElementDiscussion(page: Page) {
  await page.getByText('Изменить отдельный элемент модели', { exact: true }).press('Enter');
  await page.getByRole('button', { name: 'Новое обсуждение проектирования' }).click();
  const picker = page.getByRole('combobox', { name: 'Обсуждение для предложения' });
  const request = page.getByRole('textbox', { name: 'Запрос изменения', exact: true });
  await request.fill('Проверить архив');
  const address = new URL(page.url());
  const id = address.searchParams.get('chat');
  if (!id) throw new Error('The proposal link must identify the new discussion');
  await picker.selectOption('');
  await expect(request).toHaveCount(0);
  await page.getByRole('button', { name: 'Назад по истории' }).press('Enter');
  await expect(page).toHaveURL(address.href);
  await expect(picker).toHaveValue(id);
  await expect(request).toHaveValue('Проверить архив');
}

async function submitForm(
  page: Page,
  root: string,
  ids: { requirement: string; view: string },
  revising = false,
) {
  await page
    .getByRole('textbox', { name: 'Запрос изменения', exact: true })
    .fill(
      'Назначить сохранение поручений архиву, сравнить отдельный компонент и стоимость сопровождения.',
    );
  if (revising)
    await page
      .getByRole('textbox', { name: 'Что исправить' })
      .fill('Явно сохранить ответственность архива и сравнить независимое сопровождение.');
  await page
    .getByRole('combobox', { name: 'Требование', exact: true })
    .selectOption(ids.requirement);
  await page.getByRole('combobox', { name: 'Логический вид', exact: true }).selectOption(ids.view);
  await page
    .getByRole('checkbox', { name: 'Использовать как основание для этого предложения' })
    .check();
  const started = page.waitForResponse(
    (response) =>
      response.url().startsWith(new URL(root, page.url()).toString()) &&
      response.url().endsWith('/proposals') &&
      response.request().method() === 'POST',
  );
  const submit = page.getByRole('button', {
    name: revising ? 'Получить исправленное предложение' : 'Получить предложение',
    exact: true,
  });
  await submit.focus();
  await page.keyboard.press('Enter');
  const response = await started;
  expect(response.status()).toBe(202);
  const receipt = zProposalReceipt.parse(await response.json());
  const command = zStartProposal.parse(response.request().postDataJSON());
  const link = page.getByRole('link', {
    name: revising ? 'Открыть исправленное предложение' : 'Открыть предложение',
    exact: true,
  });
  await link.click();
  return { proposal: await readyProposal(page, root, receipt.proposal_id), command };
}
async function startIndependent(
  page: Page,
  root: string,
  chatId: string,
  original: z.infer<typeof zStartProposal>,
) {
  const response = await page.request.post(`${root}/chats/${chatId}/proposals`, {
    data: { ...original, operation_id: randomUUID(), parent_proposal_id: null, feedback: null },
  });
  expect(response.status()).toBe(202);
  const receipt = zProposalReceipt.parse(await response.json());
  return readyProposal(page, root, receipt.proposal_id);
}
function identifiers(draft: z.infer<typeof zDraftView>) {
  const requirement = draft.model?.requirements[0]?.id;
  const view = draft.model?.views[0]?.id;
  if (!requirement || !view)
    throw new Error('Imported own catalogue must expose its real requirement and view');
  return { requirement, view };
}
async function verifySourceAndChat(page: Page, task: Task, child: Proposal) {
  const card = page.locator(`#proposal-${child.proposal_id}`);
  const source = card.getByRole('link', { name: 'Открыть цитату', exact: true }).first();
  await expect(source).toHaveAttribute(
    'href',
    new RegExp(`^/tasks/${task.task_id}/documents\\?version=`),
  );
  const popup = page.waitForEvent('popup');
  await source.focus();
  await page.keyboard.press('Enter');
  const opened = await popup;
  const fragment = opened.getByRole('article', { name: 'Строка 1', exact: true });
  await expect(fragment).toContainText(brd, { timeout: 30_000 });
  await expect(fragment).toBeFocused();
  await opened.close();
  await card.getByRole('link', { name: 'Исходное обсуждение', exact: true }).click();
  const chatCard = page.locator(`#proposal-${child.proposal_id}`);
  await expect(chatCard).toBeVisible();
  await expect(chatCard).toBeFocused();
  const permanent = chatCard.getByRole('link', { name: 'Открыть предложение', exact: true });
  await expect(permanent).toHaveAttribute(
    'href',
    `/tasks/${task.task_id}/proposals/${child.proposal_id}`,
  );
  await permanent.focus();
  await expect(permanent).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(
    new RegExp(`/tasks/${task.task_id}/proposals/${child.proposal_id}$`),
  );
}
async function verifyClosedDiscussion(page: Page, root: string, task: Task, proposal: Proposal) {
  const snapshot = zChatSnapshot.parse(
    await (await page.request.get(`${root}/chats/${proposal.chat_id}`)).json(),
  );
  const closedResponse = await page.request.post(`${root}/chats/${proposal.chat_id}/state`, {
    data: {
      operation_id: randomUUID(),
      expected_revision: snapshot.chat.state_revision,
      state: 'closed',
    },
  });
  expect(closedResponse.status()).toBe(200);
  const closed = zDiscussionStateView.parse(await closedResponse.json());
  await page.goto(`/tasks/${task.task_id}/proposals?chat=${proposal.chat_id}`);
  await expect(
    page.getByText('Выбранное обсуждение недоступно или завершено.', { exact: false }),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Получить предложение', exact: true })).toHaveCount(
    0,
  );
  const reopenedResponse = await page.request.post(`${root}/chats/${proposal.chat_id}/state`, {
    data: { operation_id: randomUUID(), expected_revision: closed.state_revision, state: 'open' },
  });
  expect(reopenedResponse.status()).toBe(200);
  const reopened = zDiscussionStateView.parse(await reopenedResponse.json());
  await page.goto(`/tasks/${task.task_id}/proposals/${proposal.proposal_id}`);
  await expect(page.getByText('Принято в черновик', { exact: true })).toBeVisible();
  return { closed, reopened };
}
async function layoutEvidence(page: Page) {
  const results = [];
  for (const [width, theme] of [
    [1440, 'light'],
    [1440, 'dark'],
    [390, 'light'],
    [390, 'dark'],
    [360, 'light'],
    [360, 'dark'],
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
    const metrics = await page.locator('.proposals-page').evaluate((element) => ({
      width: element.clientWidth,
      scrollWidth: element.scrollWidth,
      viewport: window.innerWidth,
      documentWidth: document.documentElement.scrollWidth,
    }));
    expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.width + 1);
    expect(metrics.documentWidth).toBeLessThanOrEqual(width);
    await expect(
      page.getByRole('heading', { name: 'Проектирование архитектуры', exact: true }),
    ).toBeVisible();
    results.push({ theme, ...metrics });
  }
  await page.getByRole('button', { name: 'Меню', exact: true }).click();
  const menu = page.getByRole('dialog', { name: 'Меню', exact: true });
  const proposals = menu.getByRole('link', { name: 'Проектирование', exact: true });
  await proposals.focus();
  await page.keyboard.press('Enter');
  await expect(menu).not.toBeVisible();
  await expect(page.getByRole('heading', { name: 'История предложений' })).toBeVisible();
  return results;
}

async function indexFirstViewport(page: Page, taskId: string) {
  await page.goto(`/tasks/${taskId}/proposals`);
  const first = page.getByRole('region', { name: 'История предложений' }).getByRole('link').first();
  await expect(first).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Требования для проектирования' })).toHaveCount(0);
  const result = [];
  for (const width of [1440, 390]) {
    const height = width === 390 ? 844 : 900;
    await page.setViewportSize({ width, height });
    const box = await first.boundingBox();
    if (!box) throw new Error('Existing proposal title must be visible');
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.y + box.height).toBeLessThanOrEqual(height);
    result.push({ width, height, first_title_y: box.y, first_title_bottom: box.y + box.height });
  }
  return result;
}

async function verifyAcceptedModel(
  page: Page,
  task: Task,
  expected: Awaited<ReturnType<typeof architectureState>>,
  viewId: string,
) {
  const root = `/api/tasks/${task.task_id}`;
  await page.goto(`/tasks/${task.task_id}`);
  const link = page.getByRole('link', { name: viewName, exact: true });
  await expect(link).toBeVisible();
  const href = new URL((await link.getAttribute('href')) ?? '', page.url());
  expect(href.pathname).toBe(`/tasks/${task.task_id}/model`);
  expect(href.searchParams.get('draft')).toBe(String(expected.version));
  expect(href.searchParams.get('view')).toBe(viewId);
  const rendered = page.waitForResponse((response) =>
    response.url().endsWith(`${root}/model-view`),
  );
  await link.focus();
  await page.keyboard.press('Enter');
  const response = await rendered;
  expect(response.status()).toBe(200);
  const model = zModelView.parse(await response.json());
  expect(model.source).toEqual({
    kind: 'draft',
    version: expected.version,
    digest: expected.digest,
  });
  expect(model.projection.view_id).toBe(viewId);
  await expect(page.getByRole('region', { name: viewName, exact: true })).toBeVisible();
  const snapshotUrl = page.url();
  expect(new URL(snapshotUrl).searchParams.get('snapshot')).toBe(JSON.stringify(model.source));
  await page.goBack();
  await expect(page.getByRole('link', { name: viewName, exact: true })).toBeVisible();
  await page.goForward();
  await expect(page.getByRole('region', { name: viewName, exact: true })).toBeVisible();
  expect(page.url()).toBe(snapshotUrl);
  const object = model.objects[0]?.object;
  if (!object) throw new Error('Accepted model object missing');
  await page.getByRole('button', { name: object.name, exact: true }).click();
  const properties = page.getByRole('dialog');
  const identity = properties.getByText(object.id, { exact: true });
  await expect(identity).toBeHidden();
  await properties.getByText('Технические сведения объекта', { exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(identity).toBeVisible();
  await page.getByRole('button', { name: 'Закрыть свойства' }).click();
  const other = await cleanTask(page);
  const denied = await page.request.post(`/api/tasks/${other.task_id}/model-view`, {
    data: { source: model.source, view_id: viewId },
  });
  expect(denied.status()).toBe(404);
  expect(await architectureState(page, root)).toEqual(expected);
  return {
    version: expected.version,
    digest: expected.digest,
    viewId,
    objectId: object.id,
    deniedTaskId: other.task_id,
  };
}

test('own uploaded BRD reaches a first diff, rejection and child acceptance without demo preparation', async ({
  page,
}, info) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const task = await cleanTask(page);
  const root = `/api/tasks/${task.task_id}`;
  const basis = await uploadAndImport(page, task);
  const catalog = await importCatalog(page, basis);
  const ids = identifiers(catalog.draft);
  const baseline = await architectureState(page, root);
  await startElementDiscussion(page);
  const first = await submitForm(page, root, ids);
  expect(first.proposal.diff).toHaveLength(2);
  await page.getByText(/^Изменения модели \(/).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: '− Было', exact: true })).toHaveCount(2);
  const rejection = await rejectProposal(page, root, first.proposal);
  expect(await architectureState(page, root)).toEqual(baseline);
  const parent = await startIndependent(page, root, first.proposal.chat_id, first.command);
  await page.goto(`/tasks/${task.task_id}/proposals/${parent.proposal_id}`);
  await page.getByRole('button', { name: 'Исправить', exact: true }).click();
  const child = await submitForm(page, root, ids, true);
  expect(child.proposal.parent_proposal_id).toBe(parent.proposal_id);
  const stale = await startIndependent(page, root, first.proposal.chat_id, first.command);
  const acceptance = await acceptChild(page, root, child.proposal);
  const after = await architectureState(page, root);
  expect(after.version).toBe(baseline.version + 1);
  expect(after.digest).toBe(acceptance.receipt.accepted_digest);
  expect(after.head).toBe(baseline.head);
  const blockedResponse = await page.request.post(`${root}/proposals/${stale.proposal_id}/accept`, {
    data: {
      operation_id: randomUUID(),
      expected_version: stale.base_version,
      expected_review_digest: stale.review_digest,
      reason: null,
    },
  });
  expect(blockedResponse.status()).toBe(200);
  const blocked = zProposalView.parse(await blockedResponse.json());
  expect(blocked.status).toBe('stale');
  expect(blocked.accepted_version).toBeNull();
  expect(blocked.actions).not.toContain('accept');
  expect(await architectureState(page, root)).toEqual(after);
  await verifySourceAndChat(page, task, child.proposal);
  const discussion = await verifyClosedDiscussion(page, root, task, child.proposal);
  const layout = await layoutEvidence(page);
  const indexLayout = await indexFirstViewport(page, task.task_id);
  const model = await verifyAcceptedModel(page, task, after, ids.view);
  const evidencePath = info.outputPath('design-entry.json');
  await writeFile(
    evidencePath,
    JSON.stringify(
      {
        task,
        brd,
        basis,
        catalog,
        first,
        rejection,
        parent,
        child,
        acceptance,
        blocked,
        baseline,
        after,
        discussion,
        layout,
        indexLayout,
        model,
      },
      null,
      2,
    ),
  );
  await info.attach('design-entry.json', { path: evidencePath, contentType: 'application/json' });
});

async function checkDesignPreview(page: Page) {
  const preview = page.getByRole('region', { name: 'Предпросмотр связей' });
  const subject = preview.getByRole('group', { name: 'Что показать', exact: true });
  const display = preview.getByRole('group', { name: 'Как показать', exact: true });
  await expect(subject.getByRole('button')).toHaveText(['Данные и потоки', 'Системы и вызовы']);
  await expect(display.getByRole('button')).toHaveText([
    'Диаграмма',
    'Матрица связей',
    'Каталог объектов',
  ]);
  const expand = preview.getByRole('button', { name: 'Развернуть схему' });
  await expect(expand).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(900);
  await expand.press('Enter');
  const dialog = page.getByRole('dialog', { name: 'Схема предложения' });
  const flows = dialog.getByRole('img', { name: 'Предварительная схема потоков' });
  await expect(flows).toContainText('Передача поручения');
  await expect(flows).toContainText('Хранилище оригиналов');
  await page.keyboard.press('Escape');
  await expect(expand).toBeFocused();
  await expand.press('Enter');
  await dialog.getByRole('button', { name: 'Системы и вызовы' }).press('Enter');
  await expect(dialog.getByRole('img', { name: 'Предварительная схема вызовов' })).toContainText(
    'Сохранение документа',
  );
  await dialog.getByRole('button', { name: 'Матрица связей' }).press('Enter');
  const call = dialog.getByRole('row').filter({ hasText: 'Сохранение документа' });
  await expect(call).toContainText('Приём документов → Хранилище оригиналов');
  await page.setViewportSize({ width: 360, height: 900 });
  await expect(call.getByRole('cell').last()).toBeInViewport({ ratio: 0.95 });
  await dialog.getByRole('button', { name: 'Закрыть схему' }).press('Enter');
  await expect(display.getByRole('button', { name: 'Матрица связей' })).toBeFocused();
  await expect(display.getByRole('button', { name: 'Матрица связей' })).toBeInViewport();
  await display.getByRole('button', { name: 'Каталог объектов' }).press('Enter');
  await expect(preview.getByRole('cell', { name: 'Хранилище оригиналов' })).toBeVisible();
  await expect(preview.getByRole('cell', { name: 'Оператор сверки' })).toHaveCount(0);
  await page.setViewportSize({ width: 1440, height: 900 });
  await display.getByRole('button', { name: 'Диаграмма' }).press('Enter');
  await subject.getByRole('button', { name: 'Данные и потоки' }).press('Enter');
  await expect(preview.getByRole('img', { name: 'Предварительная схема потоков' })).toBeVisible();
}

async function previousDesignAndBack(page: Page, parent: Proposal, child: Proposal) {
  const previous = page.getByRole('link', { name: 'Открыть предыдущий вариант', exact: true });
  await previous.scrollIntoViewIfNeeded();
  await previous.focus();
  await expect(previous).toBeInViewport();
  const top = () => previous.evaluate((item) => item.getBoundingClientRect().top);
  const position = await top();
  await previous.press('Enter');
  await expect(page).toHaveURL(new RegExp('/proposals/' + parent.proposal_id + '$'));
  await expect(page.getByRole('region', { name: 'Архив поручений' })).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(new RegExp('/proposals/' + child.proposal_id + '$'));
  await expect(previous).toBeFocused();
  await expect.poll(async () => Math.abs((await top()) - position)).toBeLessThan(2);
  await page.getByRole('button', { name: 'Вперёд по истории' }).press('Enter');
  await expect(page).toHaveURL(new RegExp('/proposals/' + parent.proposal_id + '$'));
  await expect(page.getByRole('region', { name: 'Архив поручений' })).toBeVisible();
  await page.getByRole('button', { name: 'Назад по истории' }).press('Enter');
  await expect(page).toHaveURL(new RegExp('/proposals/' + child.proposal_id + '$'));
  await expect(previous).toBeFocused();
  await expect.poll(async () => Math.abs((await top()) - position)).toBeLessThan(2);
}

async function openAcceptedDiagrams(
  page: Page,
  proposal: Proposal,
  accepted: Awaited<ReturnType<typeof architectureState>>,
) {
  const snapshot = { kind: 'draft', version: accepted.version, digest: accepted.digest };
  const flows = page.getByRole('link', { name: 'Открыть потоки данных', exact: true });
  const calls = page.getByRole('link', { name: 'Открыть вызовы систем', exact: true });
  for (const [link, section] of [
    [flows, 'data'],
    [calls, 'interactions'],
  ] as const) {
    await expect(link).toBeVisible();
    const target = new URL((await link.getAttribute('href')) ?? '', page.url());
    expect(target.pathname).toBe(`/tasks/${proposal.task_id}/model`);
    const source = zModelView.shape.source.parse(
      JSON.parse(target.searchParams.get('snapshot') ?? 'null'),
    );
    expect(source).toEqual(snapshot);
    expect(target.searchParams.get('view')).toBe(proposal.view_id);
    expect(target.searchParams.get('section')).toBe(section);
    expect(target.searchParams.get('tab')).toBe('diagram');
  }
  await flows.press('Enter');
}

test('P05 · свой BRD без каталога, отказ, выбор состава и точное принятие', async ({
  page,
}, info) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const task = await cleanTask(page);
  const root = '/api/tasks/' + task.task_id;
  await uploadAndImport(page, task);
  const baseline = await architectureState(page, root);
  const first = await firstDesign(page, root);
  const rejection = await rejectProposal(page, root, first);
  expect(await architectureState(page, root)).toEqual(baseline);
  await page.goto('/tasks/' + task.task_id + '/proposals?chat=' + first.chat_id);
  const parent = await firstDesign(page, root);
  await page.getByRole('button', { name: 'Изменить состав' }).click();
  await page.getByLabel('Включить Оператор сверки').uncheck();
  await page.getByLabel('Название · Архив поручений').fill('Хранилище оригиналов');
  await page.getByLabel('Решение по допущению №1').selectOption('yes');
  const archive = page.getByLabel('Включить Архив поручений');
  await archive.uncheck();
  await page.getByRole('button', { name: 'Проверить выбранный состав' }).click();
  await expect(
    page.getByRole('alert').filter({ hasText: '«Передача поручения» требует «Архив поручений»' }),
  ).toBeVisible();
  await page.screenshot({ path: info.outputPath('incomplete.png') });
  expect(await architectureState(page, root)).toEqual(baseline);
  await archive.check();
  const child = await firstDesign(page, root, 'Проверить выбранный состав');
  expect(child.parent_proposal_id).toBe(parent.proposal_id);
  expect(child.view_id).toBe(parent.view_id);
  expect(child.first_design?.design.participants.map((item) => item.name)).toEqual([
    'Приём документов',
    'Хранилище оригиналов',
  ]);
  await expect(page.getByRole('region', { name: 'Хранилище оригиналов' })).toBeVisible();
  await checkDesignPreview(page);
  await previousDesignAndBack(page, parent, child);
  expect(await architectureState(page, root)).toEqual(baseline);
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    for (const theme of ['light', 'dark']) {
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      await page
        .getByRole('heading', { name: /Состав проекта/ })
        .evaluate((el) => el.scrollIntoView());
      await page.screenshot({
        path: info.outputPath('review-' + String(width) + '-' + theme + '.png'),
      });
    }
  }
  const acceptance = await acceptChild(page, root, child);
  const after = await architectureState(page, root);
  expect(after).toEqual({
    version: baseline.version + 1,
    digest: child.candidate_digest,
    head: baseline.head,
  });
  await page.reload();
  await expect(page.getByText('Принято в черновик', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: /Открыть модель черновика/ })).toBeVisible();
  await openAcceptedDiagrams(page, child, after);
  await expect(page.getByRole('group', { name: 'Что показать' }).getByRole('button')).toHaveText([
    'Данные и потоки',
    'Системы и вызовы',
  ]);
  await expect(
    page.getByRole('navigation', { name: 'Как показать' }).getByRole('button'),
  ).toHaveText(['Диаграмма', 'Матрица связей', 'Каталог объектов']);
  await expect(
    page.getByRole('button', { name: 'Хранилище оригиналов', exact: true }),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Оператор сверки' })).toHaveCount(0);
  await page.screenshot({ path: info.outputPath('accepted.png') });
  await writeFile(
    info.outputPath('first-design.json'),
    JSON.stringify({ task, baseline, rejection, parent, child, acceptance, after }, null, 2),
  );
});
