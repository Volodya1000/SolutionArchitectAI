import { displayText } from '../src/shared/ui/content/display-text';
import { createHash } from 'node:crypto';
import { writeFile } from 'node:fs/promises';
import { expect, test, type Locator, type Page, type TestInfo } from '@playwright/test';
import { z } from 'zod';
import {
  zChatSnapshot,
  zChatView,
  zDecision,
  zDraftView,
  zProposalReceipt,
  zProposalChoices,
  zProposalView,
  zStoredParse,
  zTaskArchitectureStatus,
  zViewOutput,
} from '../src/shared/api/generated/zod.gen';

type Proposal = z.infer<typeof zProposalView>;
const reportingSource = 'Синтетическая отчётность: design-reporting-demo-v1';
const request = 'Кому поручить дневную загрузку продаж? Обоснуй выбор и покажи альтернативу.';
const feedback = 'Явно сравни отдельный новый обработчик и стоимость его сопровождения.';
const reason = 'Нужно дополнительно оценить эксплуатационную стоимость отдельного обработчика.';
const demoTitle = 'Предложение изменения — синтетическая отчётность';
const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];

test.use(executablePath ? { launchOptions: { executablePath } } : {});
test.skip(
  process.env['STAGE6_DISPOSABLE_RUNTIME'] !== '1',
  'Requires tools.design_demo prepare in an explicitly disposable runtime',
);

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

type ArchitectureState = Awaited<ReturnType<typeof architectureState>>;

async function keyboardActivate(page: Page, button: Locator) {
  await expect(button).toBeEnabled();
  await button.focus();
  await expect(button).toBeFocused();
  await page.keyboard.press('Enter');
}

function proposalCard(page: Page, proposal: Pick<Proposal, 'proposal_id'>) {
  return page.locator(`#proposal-${proposal.proposal_id}`);
}

async function expectStatus(card: Locator, status: string) {
  await expect(card.getByRole('status').filter({ hasText: status })).toHaveText(status, {
    timeout: 30_000,
  });
}

async function submitProposal(
  page: Page,
  form: Locator,
  root: string,
  chatId: string,
  revising = false,
) {
  await form.getByRole('textbox', { name: 'Запрос изменения', exact: true }).fill(request);
  if (revising) await form.getByRole('textbox', { name: 'Что исправить' }).fill(feedback);
  const requirements = form.getByRole('combobox', { name: 'Требование', exact: true });
  const requirementLabel = await requirements
    .getByRole('option', { name: /^R-01 ·/ })
    .textContent();
  if (!requirementLabel) throw new Error('Prepared accepted analysis does not expose R-01');
  expect(requirementLabel).toMatch(/^R-01 · В рабочем окне/u);
  await requirements.selectOption({ label: requirementLabel });
  await form
    .getByRole('combobox', { name: 'Логический вид' })
    .selectOption({ label: 'Компоненты отчётности' });
  await expect(form.getByRole('region', { name: 'Основание предложения' })).toContainText('минут');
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
  const submit = form.getByRole('button', {
    name: revising ? 'Получить исправленное предложение' : 'Получить предложение',
    exact: true,
  });
  await expect(submit).toBeDisabled();
  await form
    .getByRole('checkbox', { name: 'Использовать как основание для этого предложения' })
    .check();
  const endpoint = `${root}/chats/${chatId}/proposals`;
  const responsePromise = page.waitForResponse(
    (response) => response.url().endsWith(endpoint) && response.request().method() === 'POST',
  );
  await keyboardActivate(page, submit);
  const response = await responsePromise;
  expect(response.status()).toBe(202);
  const started = zProposalReceipt.parse(await response.json());
  await expectStatus(proposalCard(page, started), 'Готово к рассмотрению');
  const finishedResponse = await page.request.get(`${root}/proposals/${started.proposal_id}`);
  expect(finishedResponse.ok()).toBe(true);
  return zProposalView.parse(await finishedResponse.json());
}

function assertScoped(
  value: Proposal['requirement'],
): asserts value is Extract<Proposal['requirement'], { code: unknown }> {
  if (!('code' in value)) throw new Error('Expected a scoped requirement');
}
function checkedPreview(proposal: Proposal, baseline: ArchitectureState) {
  const model = baseline.draft.model;
  if (!model) throw new Error('Prepared demo has no valid architecture model');
  expect(proposal.status).toBe('ready');
  expect(proposal.base_version).toBe(baseline.draft.version);
  expect(proposal.base_digest).toBe(baseline.digest);
  expect(proposal.observed_head).toBe(baseline.status.observed_head);
  assertScoped(proposal.requirement);
  expect(proposal.requirement.code).toBe('R-01');
  expect(proposal.diff.filter((item) => item.path.startsWith('objects/'))).toEqual([]);
  const decisions = proposal.diff.filter((item) => item.path.startsWith('decisions/'));
  expect(decisions).toHaveLength(1);
  expect(decisions[0]?.before).toBeNull();
  const decision = zDecision.parse(JSON.parse(decisions[0]?.after ?? 'null'));
  expect(model.decisions.some((item) => item.id === decision.id)).toBe(false);
  expect(decision.requirement_refs).toEqual([
    { id: proposal.requirement.id, revision: proposal.requirement.revision },
  ]);
  expect(decision.subject_refs).toHaveLength(1);
  const component = model.objects.find((item) => item.id === decision.subject_refs[0]?.id);
  if (!component)
    throw new Error('Preview assignment did not reference an existing catalog object');
  expect(component.kind).toBe('component');
  expect(component.name).toBe('Загрузчик продаж');
  expect(decision.status).toBe('accepted');
  const oldView = model.views.find((item) => item.name === 'Компоненты отчётности');
  if (!oldView) throw new Error('Prepared demo has no named logical view');
  expect(oldView.nodes.some((item) => item.object_id === component.id)).toBe(false);
  const views = proposal.diff.filter((item) => item.path.startsWith('views/'));
  expect(views).toHaveLength(1);
  const nextView = zViewOutput.parse(JSON.parse(views[0]?.after ?? 'null'));
  expect(nextView.id).toBe(oldView.id);
  expect(nextView.nodes).toEqual(expect.arrayContaining(oldView.nodes));
  const addedNodes = nextView.nodes.filter(
    (item) => !oldView.nodes.some((previous) => previous.id === item.id),
  );
  expect(addedNodes).toHaveLength(1);
  expect(addedNodes[0]?.object_id).toBe(component.id);
  return addedNodes.map((item) => item.id)[0];
}

async function checkEvidence(page: Page, proposal: Proposal, baseline: ArchitectureState) {
  const model = baseline.draft.model;
  if (!model) throw new Error('Prepared demo has no valid architecture model');
  const related = model.requirements.find((item) => item.code === 'R-06');
  const rule = model.rules.find((item) => item.code === 'ARCH-02');
  if (!related || !rule) throw new Error('Demo must include recovery and separation evidence');
  expect(proposal.evidence).toEqual(
    expect.arrayContaining([
      expect.objectContaining({ kind: 'requirement', entity_id: related.id }),
      expect.objectContaining({ kind: 'rule', entity_id: rule.id }),
    ]),
  );
  const card = proposalCard(page, proposal);
  const impact = card.getByRole('region', { name: 'Последствия изменения' });
  await expect(impact).toContainText('исполнителя для R-01 (редакция №1) — «Загрузчик продаж»');
  await expect(impact).not.toContainText('is responsible for requirement');
  await expect(card.getByRole('heading', { name: 'Обоснование', exact: true })).toBeVisible();
  await keyboardActivate(page, card.getByText('Аргументы и альтернатива'));
  await expectRationale(card, proposal);
  await expect(card.getByRole('heading', { name: 'Альтернатива и последствия' })).toBeVisible();
  await expect(card.getByText(proposal.alternative ?? '', { exact: true })).toBeVisible();
  await keyboardActivate(page, card.getByText(/^Основания утверждений \(/));
  await expect(
    card.getByText(displayText(related.original_text, { omitCode: true }), { exact: true }).first(),
  ).toBeVisible();
  await expect(
    card.getByText(displayText(rule.text, { omitCode: true }), { exact: true }).first(),
  ).toBeVisible();
  if (!('sources' in proposal.requirement)) throw new Error('Expected a scoped requirement');
  const source = proposal.requirement.sources[0];
  if (!source) throw new Error('R-01 must retain its historical source quotation');
  await checkHistoricalSource(page, proposal, source);
  await keyboardActivate(page, card.getByText(/^Изменения модели \(/));
  for (const delta of proposal.diff) {
    const change = card.getByRole('region', { name: delta.path, exact: true });
    await expect(change.getByRole('heading', { name: '− Было', exact: true })).toBeVisible();
    await expect(
      change.getByRole('heading', { name: '+ Предлагается', exact: true }),
    ).toBeVisible();
    await expect(
      change.getByText(delta.after ?? 'Удалено из модели', { exact: true }),
    ).toBeVisible();
  }
}

async function checkHistoricalSource(
  page: Page,
  proposal: Proposal,
  source: Extract<Proposal['requirement'], { sources: unknown }>['sources'][number],
) {
  const card = proposalCard(page, proposal);
  const pinnedSource = `/api/tasks/${proposal.task_id}/architecture-draft/revisions/${String(proposal.base_version)}/sources/${source.id}/parsed`;
  const href = source.view_url?.startsWith('/documents')
    ? `/tasks/${proposal.task_id}${source.view_url}`
    : (source.view_url ?? pinnedSource);
  const link = card
    .getByRole('link', { name: reportingSource })
    .and(card.getByTitle(source.quote, { exact: true }));
  await expect(link).toHaveAttribute('href', href);
  const openedSource = page.waitForEvent('popup');
  await keyboardActivate(page, link);
  const sourcePage = await openedSource;
  await sourcePage.waitForLoadState();
  expect(sourcePage.url()).toBe(new URL(href, page.url()).toString());
  if (source.view_url) {
    const selected = sourcePage.locator('.selected-fragment').first();
    await expect(selected).toBeVisible();
    await expect(selected).toBeFocused();
    const original = selected.getByText('Оригинал фрагмента', { exact: true });
    if (await original.count()) {
      await original.press('Enter');
      await expect(selected.locator('pre').filter({ hasText: source.quote })).toBeVisible();
    } else await expect(selected).toContainText(source.quote);
  }
  await sourcePage.close();
  const parsedResponse = await page.request.get(pinnedSource);
  expect(parsedResponse.ok()).toBe(true);
  const parsed = zStoredParse.parse(await parsedResponse.json());
  expect(parsed.document.fragments.some((item) => item.text.includes(source.quote))).toBe(true);
}

async function attachEvidence(page: Page, proposal: Proposal, name: string, info: TestInfo) {
  await proposalCard(page, proposal)
    .getByRole('heading', {
      name: proposal.status === 'rejected' ? 'Причина решения' : 'Обоснование',
      exact: true,
    })
    .scrollIntoViewIfNeeded();
  const screenshot = info.outputPath(`${name}.png`);
  await page.screenshot({ path: screenshot });
  await info.attach(`${name}.png`, { path: screenshot, contentType: 'image/png' });
  await attachJson(info, `${name}.json`, proposal);
}

async function attachJson(info: TestInfo, name: string, value: unknown) {
  const path = info.outputPath(name);
  await writeFile(path, JSON.stringify(value, null, 2));
  await info.attach(name, { path, contentType: 'application/json' });
}

test('real chat proposals retain rejection and independent revisions across reload', async ({
  page,
}, info) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 1400 });
  const chatsResponse = await page.request.get('/api/chats');
  expect(chatsResponse.ok()).toBe(true);
  const chats = z.array(zChatView).parse(await chatsResponse.json());
  const prepared = chats.find((chat) => chat.title === demoTitle);
  if (!prepared) throw new Error('Run tools.design_demo prepare before this opt-in browser test');
  const root = `/api/tasks/${prepared.task_id}`;
  const baseline = await architectureState(page, root);
  const createdResponse = await page.request.post('/api/chats', {
    data: { title: 'Приёмка предложений 6A' },
  });
  expect(createdResponse.status()).toBe(201);
  const chat = zChatView.parse(await createdResponse.json());
  expect(chat.task_id).toBe(prepared.task_id);
  await page.goto(`/tasks/${chat.task_id}/chats/${chat.id}`);
  await expect(page.getByRole('textbox', { name: 'Сообщение', exact: true })).toBeVisible();
  await keyboardActivate(page, page.getByRole('button', { name: 'Предложить изменение' }));
  const form = page.getByRole('group', { name: 'Основание и запрос изменения' });
  const endpoint = `${root}/chats/${chat.id}/proposals`;
  const first = await submitProposal(page, form, root, chat.id);
  await keyboardActivate(page, page.getByRole('button', { name: 'Предложить изменение' }));
  await expect(form).not.toBeVisible();
  checkedPreview(first, baseline);
  await checkEvidence(page, first, baseline);
  await attachEvidence(page, first, 'proposal-ready', info);
  expect(await architectureState(page, root)).toEqual(baseline);
  const firstCard = proposalCard(page, first);
  await keyboardActivate(page, firstCard.getByRole('button', { name: 'Отклонить', exact: true }));
  await firstCard.getByRole('textbox', { name: 'Причина отклонения' }).fill(reason);
  await keyboardActivate(page, firstCard.getByRole('button', { name: 'Подтвердить отклонение' }));
  await expectStatus(firstCard, 'Отклонено');
  await page.reload();
  await expectStatus(firstCard, 'Отклонено');
  await expect(firstCard.getByText(reason, { exact: true })).toBeVisible();
  await expect(firstCard.getByRole('button', { name: 'Отклонить', exact: true })).toHaveCount(0);
  await expect(firstCard.getByRole('button', { name: 'Принять в черновик' })).toHaveCount(0);
  const rejected = zProposalView.parse(
    await (await page.request.get(`${root}/proposals/${first.proposal_id}`)).json(),
  );
  await attachEvidence(page, rejected, 'proposal-rejected', info);
  expect(await architectureState(page, root)).toEqual(baseline);
  await keyboardActivate(page, page.getByRole('button', { name: 'Предложить изменение' }));
  const parent = await submitProposal(page, form, root, chat.id);
  await keyboardActivate(page, page.getByRole('button', { name: 'Предложить изменение' }));
  const parentNode = checkedPreview(parent, baseline);
  const parentCard = proposalCard(page, parent);
  await keyboardActivate(page, parentCard.getByRole('button', { name: 'Исправить', exact: true }));
  const revision = parentCard.getByRole('group', { name: 'Исправление отдельным предложением' });
  const child = await submitProposal(page, revision, root, chat.id, true);
  expect(child.parent_proposal_id).toBe(parent.proposal_id);
  expect(child.feedback).toBe(feedback);
  expect(child.proposal_id).not.toBe(parent.proposal_id);
  expect(child.input_digest).not.toBe(parent.input_digest);
  expect(child.review_digest).not.toBe(parent.review_digest);
  expect(child.diff).not.toEqual(parent.diff);
  expect(checkedPreview(child, baseline)).not.toBe(parentNode);
  await expectStatus(parentCard, 'Заменено исправленным предложением');
  await page.reload();
  await expectStatus(parentCard, 'Заменено исправленным предложением');
  await keyboardActivate(page, parentCard.getByText('Аргументы и альтернатива'));
  await expectRationale(parentCard, parent);
  const childCard = proposalCard(page, child);
  await expectStatus(childCard, 'Готово к рассмотрению');
  await expect(childCard.getByText(feedback, { exact: true })).toBeVisible();
  await expect(
    childCard.getByRole('link', { name: 'Открыть предыдущий вариант', exact: true }),
  ).toHaveAttribute('href', `/tasks/${parent.task_id}/proposals/${parent.proposal_id}`);
  await checkEvidence(page, child, baseline);
  await attachEvidence(page, child, 'proposal-revised', info);
  expect(await architectureState(page, root)).toEqual(baseline);
  const snapshotResponse = await page.request.get(`/api/chats/${chat.id}`);
  const snapshot = zChatSnapshot.parse(await snapshotResponse.json());
  const index = z.array(z.uuid()).parse(await (await page.request.get(endpoint)).json());
  expect(snapshot.messages.map((message) => message.id)).toEqual([
    first.message_id,
    parent.message_id,
    child.message_id,
  ]);
  expect(new Set(index)).toEqual(new Set([first.message_id, parent.message_id, child.message_id]));
  await attachJson(info, 'architecture-baseline.json', {
    before: baseline,
    after: await architectureState(page, root),
  });
});

async function expectRationale(card: Locator, proposal: Proposal) {
  const wording = await card.getByRole('region', { name: 'Обоснование предложения' }).innerText();
  expect(wording.replace('Аргументы и альтернатива', '').replace(/\s+/gu, ' ')).toContain(
    proposal.rationale?.replace(/\s+/gu, ' '),
  );
}
