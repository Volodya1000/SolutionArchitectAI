import { mkdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page } from '@playwright/test';
import { answers, send, waitForCompletedResponse } from './chat-helpers';
import {
  openAllQuestions,
  questionLink,
  readClarifications,
  runStatus,
  uploadTextAndAnalyze,
  restartWithVolumes,
} from './clarification-helpers';
import { zAnswerReview } from '../src/shared/api/generated/zod.gen';

const directory = fileURLToPath(
  new URL('../../docs/technical/evidence/chat-assumptions/', import.meta.url),
);
const statement =
  'AD подходит только для локального развёртывания. Для облака способ аутентификации ещё не выбран. Ответственный Иван, проверка пилота до запуска. Риск задержки входа, мера снижения — пилот до запуска.';
const panel = (page: Page) =>
  page.getByRole('region', { name: 'Рассмотрение ответа', exact: true });
async function review(page: Page, chat: string) {
  const response = await page.request.get('/api' + chat + '/answer-review');
  expect(response.ok()).toBe(true);
  return zAnswerReview.parse(await response.json());
}
async function screenshot(page: Page, name: string) {
  if (process.env['PRB_EVIDENCE'] !== '1') return;
  await mkdir(directory + 'images', { recursive: true });
  await page.screenshot({ path: directory + 'images/' + name + '.png', fullPage: true });
}
async function openQuestion(page: Page) {
  const result = await uploadTextAndAnalyze(
    page,
    Buffer.from(
      '# Вход пользователей\n\nR-AUTH Пользователи входят в локальное и облачное развёртывания. Способ аутентификации ещё не выбран. [clarification:authentication]\n',
    ),
  );
  const before = await readClarifications(page, result.run);
  const question = before.questions[0]!;
  expect(question.text).toBe('Как аутентифицировать пользователей локально и в облаке?');
  await page.goto('/questions?run=' + result.run + '&question=' + question.id);
  await page
    .locator('#question-' + question.id)
    .getByRole('button', { name: 'Обсудить', exact: true })
    .click();
  await expect(page).toHaveURL(/\/chats\//);
  return { ...result, before, question };
}

test('assumption alternative, partial acceptance, two-tab revision and verification persist in backend', async ({
  page,
  context,
}) => {
  test.setTimeout(180000);
  const { run, before, question } = await openQuestion(page);
  const chat = new URL(page.url()).pathname;
  await send(page, statement);
  await waitForCompletedResponse(page);
  await page.getByRole('button', { name: 'Подготовить допущение', exact: true }).click();
  await expect(panel(page).getByText('Предложение рабочего допущения · редакция 1')).toBeVisible();
  await panel(page).getByRole('button', { name: 'Отклонить предложение', exact: true }).click();
  await panel(page)
    .getByLabel('Причина пересмотра или отказа')
    .fill('Не определён облачный вариант, согласуем локальный отдельно');
  await panel(page).getByRole('button', { name: 'Подтвердить отказ' }).click();
  await expect(panel(page).getByText(/Предложение отклонено/)).toBeVisible();
  expect(await readClarifications(page, run)).toEqual(before);
  await screenshot(page, '01-refused');
  await send(page, statement + ' Принимаем только локальную область, облако оставляем открытым.');
  // The first reply remains visible while the second message is being submitted.
  await expect(answers(page)).toHaveCount(2);
  await waitForCompletedResponse(page);
  await page.getByRole('button', { name: 'Подготовить допущение', exact: true }).click();
  await expect(
    panel(page).getByRole('button', { name: 'Принять как рабочее допущение' }),
  ).toBeEnabled();
  const proposed = await review(page, chat);
  expect((await readClarifications(page, run)).decisions).toHaveLength(0);
  await screenshot(page, '02-proposal');
  let dropped = false;
  await page.route('**/answer-review', async (route) => {
    if (route.request().method() !== 'POST' || dropped) return route.continue();
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    dropped = true;
    await route.abort('failed');
  });
  await panel(page).getByRole('button', { name: 'Принять как рабочее допущение' }).click();
  await expect(panel(page).getByText(/Допущение сохранено/)).toBeVisible();
  expect(dropped).toBe(true);
  await page.unroute('**/answer-review');
  const accepted = await readClarifications(page, run);
  expect(accepted.decisions).toHaveLength(1);
  expect(accepted.risks).toHaveLength(1);
  expect(accepted.risks[0]!.status).toBe('open');
  const decision = accepted.decisions[0]!;
  expect(decision).toMatchObject({
    kind: 'assumption',
    resolution: 'pending',
    scope: 'Только локальное развёртывание',
  });
  const remainder = accepted.questions.find((q) => q.id === decision.residual_question_id)!;
  expect(remainder).toMatchObject({
    parent_question_id: question.id,
    status: 'open',
    blocking: true,
    text: 'Как аутентифицировать облачное развёртывание?',
  });
  expect(remainder.sources).toEqual(question.sources);
  await page.goto('/questions?run=' + run + '&question=' + question.id);
  await openAllQuestions(page);
  await questionLink(page, remainder).click();
  await expect(page.locator('#question-' + remainder.id)).toBeVisible();
  await screenshot(page, '03-accepted-remainder');
  await questionLink(page, question).click();
  await page
    .locator('#decision-' + decision.decision_id)
    .getByRole('button', { name: 'Обсудить', exact: true })
    .click();
  await send(
    page,
    'Иван предлагает AD только в офисной сети, проверка пилотом до запуска. Причина — уточнение области без доказанного опровержения.',
  );
  await waitForCompletedResponse(page);
  await page.getByRole('button', { name: 'Подготовить пересмотр' }).click();
  await expect(panel(page).getByText('Предложение пересмотра · редакция 1')).toBeVisible();
  const revisionChat = new URL(page.url()).pathname;
  await panel(page).getByRole('button', { name: 'Исправить', exact: true }).click();
  await panel(page)
    .getByLabel('Точный текст допущения')
    .fill('Моя локальная правка должна сохраниться');
  const second = await context.newPage();
  await second.goto(revisionChat);
  await panel(second).getByRole('button', { name: 'Исправить', exact: true }).click();
  await panel(second)
    .getByLabel('Точный текст допущения')
    .fill('AD применяется только в офисной локальной сети.');
  await panel(second)
    .getByLabel('Условия и границы применимости')
    .fill('Только офисная локальная сеть');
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
      response.url().endsWith('/answer-review') && response.request().method() === 'POST',
  );
  await panel(page).getByRole('button', { name: 'Создать новую редакцию' }).click();
  await intercepted;
  try {
    await panel(second).getByRole('button', { name: 'Создать новую редакцию' }).click();
    await expect(panel(second).getByText('Предложение пересмотра · редакция 2')).toBeVisible();
  } finally {
    release();
  }
  expect((await refused).status()).toBe(409);
  await page.unroute('**/answer-review');
  await expect(panel(page).getByText(/Команда не выполнена/)).toBeVisible();
  await expect(panel(page).getByLabel('Точный текст допущения')).toHaveValue(
    'Моя локальная правка должна сохраниться',
  );
  await page.reload();
  await expect(panel(page).getByLabel('Точный текст допущения')).toHaveValue(
    'Моя локальная правка должна сохраниться',
  );
  await expect(panel(page).getByLabel('Точный текст допущения')).toHaveAttribute('readonly');
  await screenshot(page, '04-two-tabs-draft');
  await panel(second).getByRole('button', { name: 'Подтвердить новую редакцию' }).click();
  await expect(panel(second).getByText(/Допущение сохранено/)).toBeVisible();
  const revised = await readClarifications(page, run);
  expect(revised.decisions).toHaveLength(1);
  expect(revised.decisions[0]).toMatchObject({
    decision_id: decision.decision_id,
    revision: 2,
    resolution: 'pending',
    scope: 'Только офисная локальная сеть',
  });
  expect(revised.decisions[0]!.previous_revisions[0]!.text).toBe(decision.text);
  expect(revised.risks[0]).toMatchObject({ id: accepted.risks[0]!.id, status: 'open' });
  await second.close();
  await page.goto('/questions?run=' + run + '&question=' + question.id);
  await page
    .locator('#decision-' + decision.decision_id)
    .getByRole('button', { name: 'Обсудить', exact: true })
    .click();
  await send(
    page,
    'Иван проверил пилот: локальный вход через AD успешен. Протокол проверки: 20 входов, ошибок нет.',
  );
  await waitForCompletedResponse(page);
  await page.getByRole('button', { name: 'Рассмотреть подтверждение проверки' }).click();
  await expect(
    panel(page).getByRole('button', { name: 'Подтвердить по результатам проверки' }),
  ).toBeEnabled();
  await panel(page).getByRole('button', { name: 'Отменить предложение о проверке' }).click();
  await panel(page)
    .getByLabel('Причина пересмотра или отказа')
    .fill('Уточним условия пилота перед записью');
  await panel(page).getByRole('button', { name: 'Подтвердить отказ' }).click();
  await expect(panel(page).getByText(/Предложение отклонено/)).toBeVisible();
  expect(await readClarifications(page, run)).toEqual(revised);
  await send(
    page,
    'Иван проверил пилот в офисной сети: 20 успешных входов через AD, ошибок нет. Проверка завершена.',
  );
  await expect(answers(page)).toHaveCount(2);
  await waitForCompletedResponse(page);
  await page.getByRole('button', { name: 'Рассмотреть подтверждение проверки' }).click();
  await screenshot(page, '05-verification');
  await panel(page).getByRole('button', { name: 'Подтвердить по результатам проверки' }).click();
  await expect(panel(page).getByText(/Допущение сохранено/)).toBeVisible();
  const confirmed = await readClarifications(page, run);
  expect(confirmed.decisions[0]).toMatchObject({
    decision_id: decision.decision_id,
    revision: 3,
    resolution: 'confirmed',
  });
  expect(confirmed.risks[0]!.status).toBe('closed');
  expect(confirmed.questions.find((q) => q.id === remainder.id)!.status).toBe('open');
  const savedReview = await review(page, new URL(page.url()).pathname);
  if (process.env['SAA_QUALITY_PROJECT']) await restartWithVolumes(page);
  await page.reload();
  expect(await review(page, new URL(page.url()).pathname)).toEqual(savedReview);
  expect(await readClarifications(page, run)).toEqual(confirmed);
  if (process.env['PRB_EVIDENCE'] === '1')
    await writeFile(
      directory + 'state-transitions.json',
      JSON.stringify({ before, proposed, accepted, revised, confirmed, savedReview }, null, 2) +
        '\n',
    );
});

test('a refuted accepted assumption realizes its risk and reopens the subject', async ({
  page,
}) => {
  test.setTimeout(120000);
  const { run, question } = await openQuestion(page);
  await send(page, statement);
  await waitForCompletedResponse(page);
  await page.getByRole('button', { name: 'Подготовить допущение' }).click();
  await panel(page).getByRole('button', { name: 'Принять как рабочее допущение' }).click();
  await expect(panel(page).getByText(/Допущение сохранено/)).toBeVisible();
  const accepted = await readClarifications(page, run);
  await page.goto('/questions?run=' + run + '&question=' + question.id);
  await page
    .locator('#decision-' + accepted.decisions[0]!.decision_id)
    .getByRole('button', { name: 'Обсудить', exact: true })
    .click();
  await send(
    page,
    'Иван проверил пилот: локальный вход AD не работает. Протокол: 20 ошибок входа, проверка завершена.',
  );
  await waitForCompletedResponse(page);
  await page.getByRole('button', { name: 'Рассмотреть опровержение' }).click();
  await panel(page).getByRole('button', { name: 'Зафиксировать опровержение' }).click();
  await expect(panel(page).getByText(/Допущение сохранено/)).toBeVisible();
  const refuted = await readClarifications(page, run);
  expect(refuted.decisions[0]!.resolution).toBe('rejected');
  expect(refuted.risks[0]!.status).toBe('realized');
  expect(refuted.questions.find((q) => q.id === question.id)).toMatchObject({
    revision: 2,
    status: 'open',
  });
  expect((await runStatus(page, run)).status).toBe('waiting_input');
});
