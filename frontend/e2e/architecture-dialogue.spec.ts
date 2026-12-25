import { expect, test, type Page } from '@playwright/test';
import { expectModelActions } from './chat-helpers';
import { checkDiagramHelpReturn } from './diagram-help-helpers';
import {
  zTaskOverview,
  zModelView,
  zModelData,
  zModelInteractions,
  zProposalReceipt,
  zProposalView,
  zStartDialogue,
} from '../src/shared/api/generated/zod.gen';
import {
  cleanTask,
  uploadAndImport,
  acceptChild,
  firstDesign,
  rejectProposal,
  architectureState,
  brd,
  type Proposal,
} from './design-helpers';

test.skip(
  process.env['DESIGN_ENTRY_DISPOSABLE_RUNTIME'] !== '1',
  'Requires the isolated design-entry fake LLM runtime.',
);

const reason = 'Только после записи в архив';
const manual = 'Передать исходные реквизиты поручения и сверить номер после записи.';
const flowName = 'Передача поручения';
const callName = 'Сохранение документа';
const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
type State = Awaited<ReturnType<typeof architectureState>>;

async function initialModel(page: Page) {
  const task = await cleanTask(page);
  const path = '/tasks/' + task.task_id;
  const root = '/api' + path;
  await uploadAndImport(page, task);
  const parent = await firstDesign(page, root);
  await button(page, 'Изменить состав').click();
  await page.getByLabel('Включить Оператор сверки').uncheck();
  await page.getByLabel('Решение по допущению №1').selectOption('yes');
  const basis = await firstDesign(page, root, 'Проверить выбранный состав');
  expect(basis.parent_proposal_id).toBe(parent.proposal_id);
  await acceptChild(page, root, basis);
  const state = await architectureState(page, root);
  expect(state.digest).toBe(basis.candidate_digest);
  return { root, path, state, view: basis.view_id };
}

async function readProposal(page: Page, root: string, id: string) {
  const response = await page.request.get(root + '/proposals/' + id);
  expect(response.ok()).toBe(true);
  return zProposalView.parse(await response.json());
}

async function send(
  page: Page,
  root: string,
  action: string,
  status: Proposal['status'] = 'ready',
) {
  await expect(button(page, action)).toBeEnabled();
  const posted = page.waitForResponse(
    (r) => r.url().endsWith('/proposals') && r.request().method() === 'POST',
    { timeout: 12000 },
  );
  await button(page, action).press('Enter');
  const response = await posted;
  expect(response.status()).toBe(202);
  const command = zStartDialogue.parse(response.request().postDataJSON());
  const receipt = zProposalReceipt.parse(await response.json());
  const id = receipt.proposal_id;
  await expect(page).toHaveURL(new RegExp('/proposals/' + id + '$'));
  await expect
    .poll(async () => (await readProposal(page, root, id)).status, { timeout: 30000 })
    .toBe(status);
  const proposal = await readProposal(page, root, id);
  expect(proposal).toMatchObject({
    data_subject_id: command.subject_id,
    base_digest: command.expected_digest,
    base_version: command.expected_version,
  });
  return { proposal, command };
}

async function openSubject(page: Page) {
  await page.getByRole('link', { name: /Открыть модель черновика/ }).click();
  await button(page, 'Матрица связей').click();
  await button(page, 'На схеме: ' + flowName).click();
  const selected = page.getByRole('region', { name: 'Выбранный поток' });
  await expect(selected).toContainText(flowName);
  await checkDiagramHelpReturn(
    page,
    page.getByRole('region', { name: 'Модель и схемы', exact: true }),
  );
  const edge = new URL(page.url()).searchParams.get('edge');
  await button(page, 'Свойства и основание').press('Enter');
  await expect(page.getByRole('dialog')).toContainText('Исходные реквизиты сохраняются вместе.');
  await button(page, 'Обсудить этот элемент').click();
  await expect(page.getByRole('combobox', { name: 'Предмет обсуждения' })).toHaveValue(
    String(edge),
  );
  await button(page, 'Создать обсуждение проекта').click();
  return edge;
}

async function explain(page: Page, root: string, edge: string | null, state: State) {
  await page.getByLabel('Вопрос или правка').fill('Как связаны поток и вызов архива?');
  const { proposal, command } = await send(
    page,
    root,
    'Объяснить без изменений',
    'already_accounted',
  );
  expect(command).toMatchObject({
    intent: 'explain',
    subject_id: edge,
    expected_digest: state.digest,
  });
  expect(proposal.diff).toEqual([]);
  expect(proposal.candidate_digest).toBeNull();
  expect(proposal.rationale).toContain(callName);
  expect(proposal.evidence[0]?.sources[0]?.quote).toBe(brd);
  await expect(page.getByText('Объяснение · модель без изменений')).toBeVisible();
  await expect(page.getByText(new RegExp('Поток «' + flowName + '»'))).toBeVisible();
  expect(await architectureState(page, root)).toEqual(state);
  await page.getByRole('link', { name: /К предмету обсуждения/ }).click();
}

async function change(page: Page, root: string) {
  await page
    .getByLabel('Вопрос или правка')
    .fill('Уточни момент подтверждения при сохранении поручения.');
  await page.getByLabel('Использовать принятый анализ для правки').check();
  const result = await send(page, root, 'Подготовить правку');
  expect(result.command.intent).toBe('change');
  await expect(page.getByRole('region', { name: 'Предложенные изменения' })).toContainText(
    flowName,
  );
  return result.proposal;
}
function delta(proposal: Proposal, projection: string) {
  const rows = proposal.diff.filter((d) => d.subject?.projection === projection);
  expect(rows).toHaveLength(1);
  return rows[0]?.subject;
}
async function returnFromReview(page: Page) {
  const input = page.getByRole('textbox', { name: 'Вопрос или правка' });
  const text = 'Непереданный вопрос о повторной доставке';
  await input.fill(text);
  const link = page.getByRole('link', { name: 'Вернуться к предложению' });
  await link.evaluate((el) => el.scrollIntoView({ block: 'center', behavior: 'instant' }));
  await link.focus();
  const offset = () => link.evaluate((el) => el.getBoundingClientRect().top);
  const y = await offset();
  const address = page.url();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('region', { name: 'Предложенные изменения' })).toContainText(
    callName,
  );
  await page.goBack();
  await expect(page).toHaveURL(address);
  await expect(link).toBeFocused();
  await expect(link).toBeInViewport();
  await expect(page.getByRole('region', { name: 'Выбранный поток' })).toContainText(flowName);
  await expect.poll(async () => Math.abs((await offset()) - y)).toBeLessThan(2);
  await expect(input).toHaveValue(text);
  await expect(page.getByRole('combobox', { name: 'Предмет обсуждения' })).toHaveValue(
    String(new URL(address).searchParams.get('talk')),
  );
}

async function projections(page: Page, path: string, view: string, state: State) {
  const source = { kind: 'draft', version: state.version, digest: state.digest };
  const dataResponse = page.waitForResponse((r) => r.url().endsWith('/model-data'));
  const callResponse = page.waitForResponse((r) => r.url().endsWith('/model-interactions'));
  const diagram = () => page.waitForResponse((r) => r.url().endsWith('/model-view'));
  const first = diagram();
  await page.goto(path + '/model?draft=' + state.version + '&view=' + view + '&section=data');
  const data = zModelData.parse(await (await dataResponse).json());
  const calls = zModelInteractions.parse(await (await callResponse).json());
  const flowDiagram = zModelView.parse(await (await first).json());
  await button(page, 'Матрица связей').click();
  await expect(button(page, flowName)).toBeVisible();
  const second = diagram();
  await button(page, 'Системы и вызовы').click();
  const callDiagram = zModelView.parse(await (await second).json());
  await expect(button(page, callName)).toBeVisible();
  for (const model of [data, calls, flowDiagram, callDiagram]) {
    expect(model.source).toEqual(source);
    expect(model.model_digest).toBe(state.digest);
  }
  const [flow] = data.flows;
  const [call] = calls.interactions;
  if (!flow || !call) throw new Error('Expected the saved transfer and invocation');
  expect(data.flows).toHaveLength(1);
  expect(calls.interactions).toHaveLength(1);
  expect(flow).toMatchObject({
    name: flowName,
    source: { name: 'Приём документов' },
    target: { name: 'Архив поручений' },
    interaction_id: call.id,
  });
  expect(call).toMatchObject({
    name: callName,
    initiator: { id: flow.source.id },
    receiver: { id: flow.target.id },
    flows: [{ id: flow.id }],
  });
  for (const [model, id] of [
    [flowDiagram, flow.id],
    [callDiagram, call.id],
  ] as const) {
    expect(model.projection.view_id).toBe(view);
    expect(model.projection.edges).toMatchObject([
      { entity_id: id, source_id: flow.source.id, target_id: flow.target.id },
    ]);
  }
  return { flow, call };
}

test('P06 · от объяснения на схеме до ручной правки и одной новой редакции', async ({
  page,
}, info) => {
  test.setTimeout(180000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const { root, path, state, view } = await initialModel(page);
  const edge = await openSubject(page);
  await explain(page, root, edge, state);
  const first = await change(page, root);
  await checkOverview(page, path, state.version, view, first.proposal_id);
  expect(delta(first, 'data')?.before).toContain('Исходные реквизиты сохраняются вместе.');
  expect(delta(first, 'interactions')?.after).toContain('Запрос подтверждения. При передаче');
  await rejectProposal(page, root, first, reason);
  expect(await readProposal(page, root, first.proposal_id)).toMatchObject({
    status: 'rejected',
    reason,
    accepted_version: null,
  });
  expect(await architectureState(page, root)).toEqual(state);
  await page.screenshot({ path: info.outputPath('refusal.png') });
  const next = await change(page, root);
  expect(next.parent_proposal_id).toBe(first.proposal_id);
  expect(delta(next, 'data')?.after).toContain(reason);
  expect(delta(next, 'interactions')?.after).toContain(reason);
  await page.getByRole('link', { name: /К предмету обсуждения/ }).click();
  await returnFromReview(page);
  await page.getByRole('link', { name: 'Вернуться к предложению' }).click();
  await button(page, 'Уточнить вариант вручную').click();
  await page.getByLabel('Назначение · ' + flowName).fill(manual);
  page.once('dialog', async (dialog) => {
    expect(dialog.message()).toContain('Удалить внесённые правки');
    await dialog.dismiss();
  });
  await button(page, 'Отменить правки').click();
  await expect(page.getByLabel('Назначение · ' + flowName)).toHaveValue(manual);
  await page.reload();
  await button(page, 'Уточнить вариант вручную').click();
  await expect(page.getByLabel('Назначение · ' + flowName)).toHaveValue(manual);
  const { proposal: child, command } = await send(page, root, 'Проверить мой вариант');
  expect(command.adjustment?.review_digest).toBe(next.review_digest);
  expect(child.parent_proposal_id).toBe(next.proposal_id);
  expect(delta(child, 'data')?.after).toContain(manual);
  expect(delta(child, 'interactions')).toEqual(delta(next, 'interactions'));
  await expect(page.getByRole('region', { name: 'Предложенные изменения' })).toContainText(manual);
  const comparison = page
    .getByRole('region', { name: 'Предложенные изменения' })
    .locator('.subject-diff');
  await expect(comparison.getByText('− Было', { exact: true })).toHaveCount(2);
  await expect(comparison.getByText('+ Предлагается', { exact: true })).toHaveCount(2);
  await expect(comparison.getByText(/Уточнено вручную/)).toBeVisible();
  await expect(comparison.getByText(/Предложено ИИ/)).toBeVisible();
  await expect(page.getByRole('region', { name: 'Последствия изменения' })).toContainText(
    'Связи (2)',
  );
  await expect(page.getByRole('region', { name: 'Предмет и решение' })).toContainText(
    'Содержит ручные уточнения',
  );
  expect(await architectureState(page, root)).toEqual(state);
  const accepted = await acceptChild(page, root, child);
  const after = await architectureState(page, root);
  expect(after).toEqual({ ...state, version: state.version + 1, digest: child.candidate_digest });
  expect(accepted.receipt.accepted_digest).toBe(after.digest);
  await checkOverview(page, path, after.version, view);
  await page.reload();
  await expect(page.getByText('Принято в черновик', { exact: true })).toBeVisible();
  const decision = page.getByRole('region', { name: 'Предмет и решение' });
  await expect(decision).toContainText('Содержит ручные уточнения');
  await expect(decision).toContainText('На основе редакции №' + state.version);
  const requester = 'Запрос · ' + child.author_name;
  if (child.author_name === 'Локальный архитектор')
    await expect(decision).not.toContainText(requester);
  else await expect(decision).toContainText(requester);
  await expect(decision).not.toContainText('Уточнил вручную · ' + child.author_name);
  const reviewer = 'Решение · ' + accepted.receipt.decision_actor_name;
  if (accepted.receipt.decision_actor_name === 'Локальный архитектор')
    await expect(decision).not.toContainText(reviewer);
  else await expect(decision).toContainText(reviewer);
  await expect(
    page.getByRole('link', { name: 'Открыть обе схемы · №' + after.version }),
  ).toBeVisible();
  await page.screenshot({ path: info.outputPath('reload.png') });
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.getByRole('link', { name: 'Исходное обсуждение' }).click();
  const article = (id: string) => page.locator('#proposal-' + id);
  await expect(article(child.proposal_id)).toBeFocused();
  await expectModelActions(page, 2);
  await expect(page.getByRole('textbox', { name: 'Сообщение', exact: true })).toBeInViewport({
    ratio: 1,
  });
  await expect(button(page, 'Отправить сообщение')).toBeInViewport({ ratio: 1 });
  await expect(article(child.proposal_id).getByRole('heading', { level: 3 })).toBeInViewport();
  await expect(article(first.proposal_id)).toContainText(reason);
  await expect(
    article(first.proposal_id).getByRole('link', { name: 'Открыть исправленное предложение' }),
  ).toHaveAttribute('href', path + '/proposals/' + next.proposal_id);
  await expect(
    article(next.proposal_id).getByRole('link', { name: 'Открыть исправленное предложение' }),
  ).toHaveAttribute('href', path + '/proposals/' + child.proposal_id);
  const previous = await projections(page, path, view, state);
  const current = await projections(page, path, view, after);
  expect(previous.flow.id).toBe(edge);
  expect(previous.flow.attributes).toContainEqual({
    name: 'purpose',
    value: 'Исходные реквизиты сохраняются вместе.',
  });
  expect(previous.call.attributes).toContainEqual({
    name: 'purpose',
    value: 'Инициатор передаёт поручение на хранение.',
  });
  expect(current.flow).toMatchObject({
    id: edge,
    revision: previous.flow.revision + 1,
    provenance: { kind: 'manual', author: accepted.receipt.decision_actor_id },
    readiness: reason,
  });
  expect(current.flow.attributes).toContainEqual({ name: 'purpose', value: manual });
  expect(current.call).toMatchObject({
    id: previous.call.id,
    revision: previous.call.revision + 1,
    provenance: { kind: 'ai' },
  });
  expect(current.call.attributes).toContainEqual({
    name: 'purpose',
    value: 'Запрос подтверждения. ' + reason,
  });
  expect(await architectureState(page, root)).toEqual(after);
});

async function checkOverview(
  page: Page,
  path: string,
  version: number,
  view: string,
  proposal?: string,
) {
  const overview = await page.context().newPage();
  try {
    const read = overview.waitForResponse((r) => r.url().endsWith(path + '/overview'));
    await overview.goto(path);
    const snapshot = zTaskOverview.parse(await (await read).json());
    expect(snapshot.architecture?.views.map((item) => item.id)).toEqual([view]);
    expect(snapshot.architecture?.views_count).toBe(1);
    const metrics = overview.getByRole('navigation', { name: 'Показатели задачи' });
    const diagram = metrics.getByRole('link', { name: '1 схема в модели' });
    await expect(diagram).toHaveAttribute(
      'href',
      path + '/model?draft=' + version + '&run=' + snapshot.selected_analysis?.id,
    );
    await expect(metrics.getByRole('link', { name: '7 видов артефактов' })).toBeVisible();
    if (proposal) {
      await overview.getByRole('link', { name: 'Сравнить изменения', exact: true }).click();
      await expect(overview).toHaveURL(new RegExp(path + '/proposals/' + proposal + '$'));
    } else {
      const readModel = overview.waitForResponse((r) => r.url().endsWith('/model-view'));
      await diagram.click();
      await expect(overview.getByRole('region', { name: 'Модель и схемы' })).toBeVisible();
      expect(zModelView.parse(await (await readModel).json()).source).toMatchObject({
        kind: 'draft',
        version,
      });
    }
  } finally {
    await overview.close();
  }
}
