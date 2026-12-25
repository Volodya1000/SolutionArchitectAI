import { createHash } from 'node:crypto';
import { writeFile } from 'node:fs/promises';
import { expect, test, type Locator, type Page, type TestInfo } from '@playwright/test';
import { z } from 'zod';
import { displayText } from '../src/shared/ui/content/display-text';
import {
  zArchitectureModel,
  zChatSnapshot,
  zChatView,
  zDiagramView,
  zDraftView,
  zOperationView,
  zProposalCommand,
  zProposalReceipt,
  zProposalChoices,
  zProposalView,
  zPublicationResult,
  zPublishDraft,
  zRevisionView,
  zTaskArchitectureStatus,
} from '../src/shared/api/generated/zod.gen';

type Proposal = z.infer<typeof zProposalView>;
const reportingSource = 'Синтетическая отчётность: design-reporting-demo-v1';
type Diagram = z.infer<typeof zDiagramView>;
type ProposalCommand = z.infer<typeof zProposalCommand>;
type ArchitectureModel = z.infer<typeof zArchitectureModel>;
const viewName = 'Компоненты отчётности';
const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];

test.use(executablePath ? { launchOptions: { executablePath } } : {});
test.skip(
  process.env['STAGE6B_DISPOSABLE_RUNTIME'] !== '1',
  'Requires a separate disposable copy of the prepared stage 6A V2 demo',
);

async function activate(page: Page, control: Locator) {
  await expect(control).toBeEnabled();
  await control.focus();
  await expect(control).toBeFocused();
  await page.keyboard.press('Enter');
}

async function architectureState(page: Page, root: string) {
  const draftResponse = await page.request.get(`${root}/architecture-draft`);
  const statusResponse = await page.request.get(`${root}/architecture`);
  expect(draftResponse.ok()).toBe(true);
  expect(statusResponse.ok()).toBe(true);
  const draft = zDraftView.parse(await draftResponse.json());
  const status = zTaskArchitectureStatus.parse(await statusResponse.json());
  return {
    draft,
    status,
    digest: createHash('sha256')
      .update(draft.canonical_json ?? '')
      .digest('hex'),
  };
}

function proposalCard(page: Page, proposal: Pick<Proposal, 'proposal_id'>) {
  return page.locator(`#proposal-${proposal.proposal_id}`);
}

async function expectStatus(card: Locator, status: string) {
  await expect(card.getByRole('status').filter({ hasText: status })).toHaveText(status, {
    timeout: 30_000,
  });
}

async function generateProposal(page: Page, root: string, chatId: string) {
  await activate(page, page.getByRole('button', { name: 'Предложить изменение', exact: true }));
  const form = page.getByRole('group', { name: 'Основание и запрос изменения' });
  await form
    .getByRole('textbox', { name: 'Запрос изменения', exact: true })
    .fill('Кому поручить дневную загрузку продаж? Обоснуй выбор и покажи альтернативу.');
  const requirements = form.getByRole('combobox', { name: 'Требование', exact: true });
  const label = await requirements.getByRole('option', { name: /^R-01 ·/ }).textContent();
  if (!label) throw new Error('The prepared accepted analysis must expose R-01');
  await requirements.selectOption({ label });
  await form.getByRole('combobox', { name: 'Логический вид' }).selectOption({ label: viewName });
  const choicesResponse = await page.request.get(`${root}/chats/${chatId}/proposal-choices`);
  expect(choicesResponse.ok()).toBe(true);
  const choices = zProposalChoices.parse(await choicesResponse.json());
  const selectedRequirement = await requirements.inputValue();
  const requirement = choices.requirements.find((item) => item.id === selectedRequirement);
  if (!requirement) throw new Error('Selected requirement is missing from the pinned choices');
  const basis = form.getByRole('region', { name: 'Основание предложения', exact: true });
  await expect(
    basis.getByRole('heading', { name: `Требование ${requirement.code}`, exact: true }),
  ).toBeVisible();
  await expect(
    basis.getByText(displayText(requirement.text, { omitCode: true }), { exact: true }),
  ).toBeVisible();
  await expect(
    basis.getByText(`Редакция требования №${requirement.revision}`, { exact: true }),
  ).toBeVisible();
  expect(requirement.sources.length).toBeGreaterThan(0);
  for (const source of requirement.sources) {
    const href = source.view_url?.startsWith('/documents')
      ? `${root.replace(/^\/api/, '')}${source.view_url}`
      : (source.view_url ??
        `${root}/architecture-draft/revisions/${choices.base_version}/sources/${source.id}/parsed`);
    expect(source.locator).toContain(reportingSource);
    await expect(basis.getByRole('link', { name: reportingSource, exact: true })).toHaveAttribute(
      'href',
      href,
    );
  }
  const submit = form.getByRole('button', { name: 'Получить предложение', exact: true });
  await expect(submit).toBeDisabled();
  await form
    .getByRole('checkbox', { name: 'Использовать как основание для этого предложения' })
    .check();
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith(`${root}/chats/${chatId}/proposals`) &&
      response.request().method() === 'POST',
  );
  await activate(page, submit);
  const response = await responsePromise;
  expect(response.status()).toBe(202);
  const started = zProposalReceipt.parse(await response.json());
  await expectStatus(proposalCard(page, started), 'Готово к рассмотрению');
  await activate(page, page.getByRole('button', { name: 'Предложить изменение', exact: true }));
  const readyResponse = await page.request.get(`${root}/proposals/${started.proposal_id}`);
  expect(readyResponse.ok()).toBe(true);
  return zProposalView.parse(await readyResponse.json());
}

async function acceptWithLostResponse(page: Page, root: string, ready: Proposal) {
  const endpoint = `${root}/proposals/${ready.proposal_id}/accept`;
  let committed: Proposal | undefined;
  let original: ProposalCommand | undefined;
  await page.route(
    `**${endpoint}`,
    async (route) => {
      original = zProposalCommand.parse(route.request().postDataJSON());
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      committed = zProposalView.parse(await response.json());
      await route.abort('failed');
    },
    { times: 1 },
  );
  const failed = page.waitForEvent('requestfailed', {
    predicate: (request) => request.url().endsWith(endpoint),
  });
  await activate(
    page,
    proposalCard(page, ready).getByRole('button', { name: 'Принять в черновик', exact: true }),
  );
  await failed;
  await expect(
    proposalCard(page, ready).getByRole('button', { name: 'Проверить / повторить решение' }),
  ).toBeVisible();
  if (!committed || !original) throw new Error('The original acceptance did not commit');
  expect(committed.status).toBe('accepted');
  await page.reload();
  const card = proposalCard(page, ready);
  await expectStatus(card, 'Принято в черновик');
  const replayRequest = page.waitForRequest(
    (request) => request.url().endsWith(endpoint) && request.method() === 'POST',
  );
  const replayResponse = page.waitForResponse(
    (response) => response.url().endsWith(endpoint) && response.request().method() === 'POST',
  );
  await activate(page, card.getByRole('button', { name: 'Проверить / повторить решение' }));
  const replayedCommand = zProposalCommand.parse((await replayRequest).postDataJSON());
  const response = await replayResponse;
  expect(response.status()).toBe(200);
  const accepted = zProposalView.parse(await response.json());
  expect(replayedCommand).toEqual(original);
  expect(accepted).toEqual(committed);
  await expect(card.getByRole('button', { name: 'Проверить / повторить решение' })).toHaveCount(0);
  await expect(card.getByRole('button', { name: 'Принять в черновик', exact: true })).toHaveCount(
    0,
  );
  return { accepted, command: original };
}

async function publishAccepted(page: Page, root: string, accepted: Proposal) {
  const publication = proposalCard(page, accepted).getByRole('region', {
    name: 'Публикация принятого черновика №3',
  });
  const publish = publication.getByRole('button', { name: 'Опубликовать черновик №3' });
  await expect(publish).toBeDisabled();
  await publication
    .getByRole('textbox', { name: 'Причина публикации', exact: true })
    .fill('Публикация проверенного назначения дневной загрузки продаж после приёмки черновика.');
  const requestPromise = page.waitForRequest((request) =>
    request.url().endsWith(`${root}/architecture/publications`),
  );
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith(`${root}/architecture/publications`) &&
      response.request().method() === 'POST',
  );
  await activate(page, publish);
  const command = zPublishDraft.parse((await requestPromise).postDataJSON());
  const response = await responsePromise;
  expect(response.status()).toBe(200);
  const receipt = zPublicationResult.parse(await response.json());
  await expect(publication.getByText('Черновик №3 опубликован.', { exact: true })).toBeVisible();
  const commit = publication.getByText(`Git commit: ${receipt.commit_sha}`, { exact: true });
  await expect(commit).toBeHidden();
  await expect(
    publication.getByText(
      'Опубликованный снимок дополнен результатами проверки источников и структуры. Принятый черновик №3 остаётся неизменным.',
      { exact: true },
    ),
  ).toBeVisible();
  await activate(page, publication.getByText('Технические сведения публикации', { exact: true }));
  await expect(commit).toBeVisible();
  await expect(
    publication.getByText(`Digest принятого черновика: ${accepted.accepted_digest ?? ''}`, {
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    publication.getByText(`Digest опубликованного снимка: ${receipt.model_digest}`, {
      exact: true,
    }),
  ).toBeVisible();
  await expect(publish).toHaveCount(0);
  await expect(
    publication.getByRole('textbox', { name: 'Причина публикации', exact: true }),
  ).toHaveCount(0);
  return { receipt, command };
}

function diagramCard(page: Page, diagram: Diagram) {
  const revision =
    diagram.source.kind === 'draft'
      ? `Черновик №${String(diagram.source.version)}`
      : 'Git-редакция';
  const card = page.getByRole('figure', { name: `Схема: ${viewName} · ${revision}`, exact: true });
  return diagram.source.kind === 'git'
    ? card.filter({ has: page.getByText(`Git SHA: ${diagram.source.sha}`, { exact: true }) })
    : card;
}

function checkedGraph(diagram: Diagram) {
  const lines = diagram.projection.puml.split('\n');
  expect(lines[0]).toBe('@startuml');
  expect(lines[1]).toBe(
    `' task=${diagram.task_id} view=${diagram.projection.view_id} model_digest=${diagram.model_digest}`,
  );
  expect(lines[2]).toBe(`' ${diagram.revision_label}`);
  return [lines[0], ...lines.slice(3)].join('\n');
}

async function addPinnedDiagram(page: Page, ready: Proposal, label: string) {
  const publication = proposalCard(page, ready).getByRole('region', {
    name: 'Публикация принятого черновика №3',
  });
  const shortcut = publication.getByRole('button', { name: label, exact: true });
  await activate(page, shortcut);
  const views = publication.getByRole('combobox', { name: 'Представление', exact: true });
  await expect(views).toHaveValue(ready.view_id);
  await views.selectOption({ label: viewName });
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/chats/${ready.chat_id}/diagrams`) &&
      response.request().method() === 'POST',
  );
  await activate(page, publication.getByRole('button', { name: 'Добавить в историю чата' }));
  const response = await responsePromise;
  expect(response.status()).toBe(201);
  const diagram = zDiagramView.parse(await response.json());
  await activate(page, shortcut);
  const image = diagramCard(page, diagram).getByRole('img');
  await image.scrollIntoViewIfNeeded();
  await expect(image).toBeVisible({ timeout: 15000 });
  await expect
    .poll(() => image.evaluate((item: HTMLImageElement) => item.naturalWidth))
    .toBeGreaterThan(0);
  const svg = await page.request.get(
    `/api/tasks/${ready.task_id}/diagrams/${diagram.message_id}/files/svg`,
  );
  expect(svg.ok()).toBe(true);
  expect(svg.headers()['content-type']).toContain('image/svg+xml');
  expect(
    createHash('sha256')
      .update(await svg.body())
      .digest('hex'),
  ).toBe(diagram.svg_digest);
  return diagram;
}

async function showManifest(page: Page, diagram: Diagram) {
  const card = diagramCard(page, diagram);
  await activate(page, card.getByText(/^Объекты и отношения \(/));
  await card
    .getByRole('searchbox', { name: 'Найти объект или отношение' })
    .fill('Загрузчик продаж');
  await activate(page, card.getByText('Диагностика для разработчика', { exact: true }));
  await expect(
    card.getByText(`SHA-256 модели: ${diagram.model_digest}`, { exact: true }),
  ).toBeVisible();
  const loader = diagram.projection.nodes.find((node) => node.name === 'Загрузчик продаж');
  if (loader) {
    await expect(
      card.getByText(`${loader.marker} · ${loader.name}`, { exact: true }),
    ).toBeVisible();
    await expect(card.getByText(loader.entity_id, { exact: true })).toBeVisible();
    await expect(card.getByText(loader.instance_id, { exact: true })).toBeVisible();
    expect(loader.instance_id).not.toBe(loader.entity_id);
  } else {
    await expect(card.getByText(/N\d+ · Загрузчик продаж/)).toHaveCount(0);
  }
}

function checkPublishedModel(accepted: ArchitectureModel, published: ArchitectureModel) {
  const { checks: previous, check_report: previousReport, ...acceptedRecords } = accepted;
  const { checks, check_report: report, ...publishedRecords } = published;
  expect(publishedRecords).toEqual(acceptedRecords);
  const previousIds = new Set(previous.map((check) => check.id));
  expect(checks.filter((check) => previousIds.has(check.id))).toEqual(previous);
  expect(new Set(checks.map((check) => check.id)).size).toBe(checks.length);
  const added = checks.filter((check) => !previousIds.has(check.id));
  const sourceChecks = added.filter((check) => check.method === 'original_bytes_and_saved_parse');
  const structuralChecks = added.filter((check) => check.method === 'runtime_structure');
  expect(structuralChecks).toHaveLength(1);
  expect(structuralChecks[0]).toMatchObject({
    method: 'runtime_structure',
    validator_id: 'runtime_structure',
    result: 'passed',
    freshness: 'current',
    origin: 'runtime',
    details: 'Structure only; architecture semantics have not been checked',
  });
  expect(sourceChecks).toHaveLength(accepted.sources.length);
  expect(added).toHaveLength(sourceChecks.length + 1);
  expect(sourceChecks.flatMap((check) => check.source_ids).sort()).toEqual(
    accepted.sources.map((source) => source.id).sort(),
  );
  for (const check of sourceChecks) {
    expect(check).toMatchObject({
      method: 'original_bytes_and_saved_parse',
      validator_id: 'immutable_source_pin',
      result: 'passed',
      freshness: 'current',
      origin: 'runtime',
    });
    expect(check.source_ids).toHaveLength(1);
  }
  expect(report).toEqual({
    ...previousReport,
    method: 'not_run',
    check_ids: [...previousReport.check_ids, ...added.map((check) => check.id)].sort(),
  });
}

async function saveJson(info: TestInfo, name: string, value: unknown) {
  const path = info.outputPath(`${name}.json`);
  await writeFile(path, JSON.stringify(value, null, 2));
  await info.attach(`${name}.json`, { path, contentType: 'application/json' });
}

async function saveScreenshot(page: Page, info: TestInfo, name: string, target: Locator) {
  await target.scrollIntoViewIfNeeded();
  const path = info.outputPath(`${name}.png`);
  await page.screenshot({ path });
  await info.attach(`${name}.png`, { path, contentType: 'image/png' });
}

test('accepted proposal recovers its lost receipt, publishes once, and retains three pinned diagrams', async ({
  page,
}, info) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 1440, height: 1400 });
  const chats = z.array(zChatView).parse(await (await page.request.get('/api/chats')).json());
  const prepared = chats.find(
    (chat) => chat.title === 'Предложение изменения — синтетическая отчётность',
  );
  if (!prepared) throw new Error('Prepare a separate stage 6A demo copy before this browser test');
  const root = `/api/tasks/${prepared.task_id}`;
  const baseline = await architectureState(page, root);
  expect(baseline.draft.version).toBe(2);
  const originalRevision = zRevisionView.parse(
    await (
      await page.request.get(
        `${root}/architecture/revisions/${baseline.status.observed_head ?? ''}`,
      )
    ).json(),
  );
  const model = baseline.draft.model;
  if (!model) throw new Error('The prepared demo has no valid model');
  const loader = model.objects.find((object) => object.name === 'Загрузчик продаж');
  const oldView = model.views.find((view) => view.name === viewName);
  if (!loader || !oldView)
    throw new Error('The prepared catalog or named logical view is incomplete');
  expect(oldView.nodes.some((node) => node.object_id === loader.id)).toBe(false);
  const chatResponse = await page.request.post('/api/chats', {
    data: { title: 'Приёмка предложения и публикации 6B' },
  });
  expect(chatResponse.status()).toBe(201);
  const chat = zChatView.parse(await chatResponse.json());
  expect(chat.task_id).toBe(prepared.task_id);
  await page.goto(`/tasks/${prepared.task_id}/chats/${chat.id}`);
  const ready = await generateProposal(page, root, chat.id);
  expect(ready.status).toBe('ready');
  expect(ready.base_digest).toBe(baseline.digest);
  expect(ready.observed_head).toBe(baseline.status.observed_head);
  expect(await architectureState(page, root)).toEqual(baseline);
  await saveJson(info, 'proposal-ready', ready);

  const acceptance = await acceptWithLostResponse(page, root, ready);
  const acceptedState = await architectureState(page, root);
  expect(acceptance.accepted.accepted_version).toBe(3);
  expect(acceptance.accepted.accepted_digest).toBe(ready.candidate_digest);
  expect(acceptedState.draft.version).toBe(3);
  expect(acceptedState.digest).toBe(ready.candidate_digest);
  expect(acceptedState.status.observed_head).toBe(baseline.status.observed_head);
  expect((await page.request.get(`${root}/architecture-draft/revisions/4`)).status()).toBe(404);
  await saveJson(info, 'acceptance-recovered', acceptance);
  await saveScreenshot(
    page,
    info,
    'proposal-accepted',
    proposalCard(page, ready).getByRole('region', { name: 'Публикация принятого черновика №3' }),
  );

  const publication = await publishAccepted(page, root, acceptance.accepted);
  await saveJson(info, 'publication-receipt', publication);
  await saveScreenshot(
    page,
    info,
    'proposal-published',
    proposalCard(page, ready).getByRole('region', { name: 'Публикация принятого черновика №3' }),
  );
  expect(publication.command.draft_version).toBe(3);
  expect(publication.command.expected_head).toBe(baseline.status.observed_head);
  expect(publication.receipt.draft_version).toBe(3);
  expect(publication.receipt.commit_sha).not.toBe(baseline.status.observed_head);
  const revision = zRevisionView.parse(
    await (
      await page.request.get(`${root}/architecture/revisions/${publication.receipt.commit_sha}`)
    ).json(),
  );
  expect(revision.parent_shas).toEqual([baseline.status.observed_head]);
  expect(revision.revision.model_digest).toBe(publication.receipt.model_digest);
  if (!acceptedState.draft.model) throw new Error('The accepted immutable draft is unavailable');
  checkPublishedModel(acceptedState.draft.model, revision.model);
  const operation = zOperationView.parse(
    await (
      await page.request.get(`${root}/architecture/operations/${publication.command.operation_id}`)
    ).json(),
  );
  expect(operation.outcome).toBe('succeeded');
  expect(zPublicationResult.parse(operation.result)).toEqual(publication.receipt);
  const publishedState = await architectureState(page, root);
  expect(publishedState.draft.version).toBe(3);
  expect(publishedState.digest).toBe(ready.candidate_digest);
  expect(publishedState.status.observed_head).toBe(publication.receipt.commit_sha);
  expect(publishedState.status.published_draft_version).toBe(3);
  expect(publishedState.status.published_head).toBe(publication.receipt.commit_sha);
  expect((await page.request.get(`${root}/architecture-draft/revisions/4`)).status()).toBe(404);

  const before = await addPinnedDiagram(page, ready, 'Показать схему до изменения');
  const draft = await addPinnedDiagram(page, ready, 'Показать принятую схему');
  const published = await addPinnedDiagram(page, ready, 'Показать опубликованную схему');
  await saveJson(info, 'diagram-comparison', { before, draft, published });
  expect(before.source).toEqual({ kind: 'git', sha: baseline.status.observed_head });
  expect(draft.source).toEqual({ kind: 'draft', version: 3, digest: ready.candidate_digest });
  expect(published.source).toEqual({ kind: 'git', sha: publication.receipt.commit_sha });
  expect(before.model_digest).toBe(originalRevision.revision.model_digest);
  expect(draft.model_digest).toBe(ready.candidate_digest);
  expect(published.model_digest).toBe(publication.receipt.model_digest);
  expect(before.projection.view_id).toBe(oldView.id);
  expect(draft.projection.view_id).toBe(oldView.id);
  checkedGraph(before);
  expect({ ...published.projection, puml: checkedGraph(published) }).toEqual({
    ...draft.projection,
    puml: checkedGraph(draft),
  });
  expect(
    before.projection.nodes.map((node) => ({
      entity_id: node.entity_id,
      instance_id: node.instance_id,
    })),
  ).toEqual(
    expect.arrayContaining(
      oldView.nodes.map((node) => ({ entity_id: node.object_id, instance_id: node.id })),
    ),
  );
  expect(before.projection.nodes).toHaveLength(oldView.nodes.length);
  expect(before.projection.nodes.filter((node) => node.entity_id === loader.id)).toEqual([]);
  const newLoader = draft.projection.nodes.filter((node) => node.entity_id === loader.id);
  expect(newLoader).toHaveLength(1);
  expect(draft.projection.nodes).toHaveLength(before.projection.nodes.length + 1);
  await showManifest(page, before);
  await showManifest(page, draft);
  await showManifest(page, published);
  await saveScreenshot(page, info, 'diagram-published', diagramCard(page, published));
  await saveJson(info, 'architecture-transition', {
    baseline,
    originalRevision,
    acceptedState,
    publishedState,
    publication,
    revision,
    operation,
  });
  await page.reload();
  await expectStatus(proposalCard(page, ready), 'Принято в черновик');
  for (const diagram of [before, draft, published]) {
    await expect(diagramCard(page, diagram).getByRole('img')).toBeVisible();
  }
  const snapshot = zChatSnapshot.parse(
    await (await page.request.get(`/api/chats/${chat.id}`)).json(),
  );
  expect(snapshot.messages.map((message) => message.id)).toEqual([
    ready.message_id,
    before.message_id,
    draft.message_id,
    published.message_id,
  ]);
  expect(await architectureState(page, root)).toEqual(publishedState);
});
