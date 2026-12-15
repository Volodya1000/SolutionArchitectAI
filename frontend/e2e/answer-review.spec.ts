import { expect, test, type Page } from '@playwright/test';
import { send, waitForCompletedResponse, answers } from './chat-helpers';
import { readClarifications, uploadAndAnalyze, restartWithVolumes } from './clarification-helpers';
import { zAnswerReview } from '../src/shared/api/generated/zod.gen';

async function review(page: Page, chat: string) {
  const response = await page.request.get('/api' + chat + '/answer-review');
  expect(response.ok()).toBe(true);
  return zAnswerReview.parse(await response.json());
}

test('answer a pinned question through chat and restore the exact receipt', async ({ page }) => {
  test.setTimeout(120000);
  const { run } = await uploadAndAnalyze(page, 'incomplete');
  const before = await readClarifications(page, run);
  const question = before.questions[0]!;
  await page.goto('/questions?run=' + run + '&question=' + question.id);
  const card = page.locator('#question-' + question.id);
  await card
    .getByRole('textbox', { name: 'Ответ архитектора', exact: true })
    .fill('Черновик формы');
  await card.getByRole('button', { name: 'Обсудить', exact: true }).click();
  await expect(page).toHaveURL(/\/chats\//);
  const chat = new URL(page.url()).pathname;
  await expect(page.getByText('Вопрос · редакция ' + question.revision)).toBeVisible();
  await page.getByRole('link', { name: 'Вернуться к вопросу' }).click();
  await expect(card.getByRole('textbox', { name: 'Ответ архитектора', exact: true })).toHaveValue(
    'Черновик формы',
  );
  await page.goto(chat);
  await send(page, 'Отклонять запрос даты вне окна.');
  await waitForCompletedResponse(page);
  await send(page, 'Показать допустимый диапазон дат.');
  await expect(answers(page)).toHaveCount(2);
  await waitForCompletedResponse(page);
  await page.getByRole('button', { name: 'Подготовить ответ' }).click();
  const panel = page.getByRole('region', { name: 'Рассмотрение ответа' });
  await expect(
    panel.getByText('Отклонять запрос даты вне окна. Показать допустимый диапазон дат.'),
  ).toBeVisible();
  const draft = await review(page, chat);
  expect(draft.events).toHaveLength(1);
  expect((await readClarifications(page, run)).decisions).toHaveLength(0);
  await page.reload();
  await panel.getByRole('button', { name: 'Исправить' }).click();
  expect(await review(page, chat)).toEqual(draft);
  const answer = 'Отклонять запрос и показывать допустимый диапазон дат только при выходе за окно.';
  await panel.getByLabel('Ответ со всеми условиями').fill(answer);
  await panel.getByRole('button', { name: 'Создать новую редакцию' }).click();
  await expect(panel.getByText('Предложение ответа · редакция 2')).toBeVisible();
  let dropped = false;
  await page.route('**/answer-review', async (route) => {
    if (route.request().method() !== 'POST' || dropped) return route.continue();
    const reply = await route.fetch();
    expect(reply.status()).toBe(200);
    dropped = true;
    await route.abort('failed');
  });
  await panel.getByRole('button', { name: 'Сохранить ответ' }).click();
  await expect(panel.getByText(/Ответ сохранён ·/)).toBeVisible();
  expect(dropped).toBe(true);
  await expect(panel.getByText(/Команда не выполнена/)).toHaveCount(0);
  const saved = await review(page, chat);
  const applied = saved.events.at(-1);
  if (applied?.kind !== 'applied') throw new Error('Expected a receipt');
  const decisions = (await readClarifications(page, run)).decisions;
  expect(decisions).toEqual([applied.receipt]);
  expect(decisions[0]).toMatchObject({
    kind: 'answer',
    text: answer,
    question_id: question.id,
    question_revision: question.revision,
  });
  await panel.getByRole('link', { name: 'К сохранённому ответу' }).click();
  await expect(card.getByText(answer, { exact: true })).toBeVisible();
  await page.goto(chat);
  await page.reload();
  await expect(panel.getByText(/Ответ сохранён ·/)).toBeVisible();
  if (process.env['SAA_QUALITY_PROJECT']) await restartWithVolumes(page);
  await page.reload();
  await expect(panel.getByText(/Ответ сохранён ·/)).toBeVisible();
  expect(await review(page, chat)).toEqual(saved);
  expect((await readClarifications(page, run)).decisions).toEqual(decisions);
});

test('keeps an editor draft through a real two-tab revision conflict without extra writes', async ({
  page,
  context,
}) => {
  test.setTimeout(120000);
  const { run } = await uploadAndAnalyze(page, 'incomplete');
  const before = await readClarifications(page, run);
  const question = before.questions[0]!;
  await page.goto('/questions?run=' + run + '&question=' + question.id);
  await page
    .locator('#question-' + question.id)
    .getByRole('button', { name: 'Обсудить', exact: true })
    .click();
  await expect(page).toHaveURL(/\/chats\//);
  const chat = new URL(page.url()).pathname;
  await send(page, 'Резерв действует 24 часа от создания, повторный запрос не продлевает его.');
  await waitForCompletedResponse(page);
  const panel = page.getByRole('region', { name: 'Рассмотрение ответа' });
  await panel.getByRole('button', { name: 'Подготовить ответ' }).click();
  await expect(panel.getByText('Предложение ответа · редакция 1')).toBeVisible();
  const original = await review(page, chat);
  const peer = await context.newPage();
  await peer.goto(chat);
  const peerPanel = peer.getByRole('region', { name: 'Рассмотрение ответа' });
  await peerPanel.getByRole('button', { name: 'Исправить' }).click();
  await peerPanel.getByLabel('Ответ со всеми условиями').fill('Редакция другой вкладки');
  await panel.getByRole('button', { name: 'Исправить' }).click();
  const text = 'Мой резерв: 24 часа, от создания, без продления';
  const basis = 'Моё основание и исключения';
  await panel.getByLabel('Ответ со всеми условиями').fill(text);
  await panel.getByRole('textbox', { name: 'Основание', exact: true }).fill(basis);
  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let arrived = () => {};
  const intercepted = new Promise<void>((resolve) => {
    arrived = resolve;
  });
  await page.route('**/answer-review', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    arrived();
    await held;
    return route.continue();
  });
  const refused = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === '/api' + chat + '/answer-review' &&
      response.request().method() === 'POST',
  );
  await panel.getByRole('button', { name: 'Создать новую редакцию' }).click();
  await intercepted;
  try {
    await peerPanel.getByRole('button', { name: 'Создать новую редакцию' }).click();
    await expect(peerPanel.getByText('Предложение ответа · редакция 2')).toBeVisible();
  } finally {
    release();
  }
  expect((await refused).status()).toBe(409);
  await expect(panel.getByText(/Команда не выполнена/)).toBeVisible();
  await expect(panel.getByText(/Появилась новая редакция/)).toBeVisible();
  await expect(panel.getByLabel('Ответ со всеми условиями')).toHaveValue(text);
  await expect(panel.getByRole('textbox', { name: 'Основание', exact: true })).toHaveValue(basis);
  await expect(panel.getByRole('button', { name: 'Создать новую редакцию' })).toBeDisabled();
  await panel.getByRole('button', { name: 'Показать новую редакцию' }).click();
  await expect(panel.getByText('Редакция другой вкладки', { exact: true })).toBeVisible();
  await expect(panel.getByLabel('Ответ со всеми условиями')).toHaveValue(text);
  const updated = await review(page, chat);
  expect(updated.events).toHaveLength(2);
  expect(updated.events[0]).toEqual(original.events[0]);
  expect(updated.events[1]).toMatchObject({
    kind: 'answer',
    answer: { text: 'Редакция другой вкладки' },
  });
  await page.unroute('**/answer-review');
  const restored = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === '/api' + chat + '/answer-review' &&
      response.request().method() === 'GET' &&
      response.ok(),
  );
  await page.reload();
  await restored;
  await expect(panel.getByLabel('Ответ со всеми условиями')).toHaveValue(text);
  await expect(panel.getByRole('textbox', { name: 'Основание', exact: true })).toHaveValue(basis);
  expect(await review(page, chat)).toEqual(updated);
  const after = await readClarifications(page, run);
  expect(after.decisions).toEqual(before.decisions);
  expect(after.resume_version).toBe(before.resume_version);
  await peer.close();
});
