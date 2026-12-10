import { writeFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';
import {
  zDraftView,
  zProposalReceipt,
  zProposalView,
  zPublicationResult,
  zTaskArchitectureStatus,
} from '../src/shared/api/generated/zod.gen';

const chatId = process.env['APPLICABILITY_CHAT_ID'];
const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use({
  viewport: { width: 1360, height: 1800 },
  ...(executablePath ? { launchOptions: { executablePath } } : {}),
});
test.skip(
  !chatId || process.env['APPLICABILITY_DISPOSABLE_RUNTIME'] !== '1',
  'Requires the isolated reporting catalogue plus the sourced payroll constraint.',
);

test('architect confirms scope, accepts atomically and separately publishes through the application', async ({
  page,
}, info) => {
  test.setTimeout(60_000);
  const root = '/api/tasks/10000000-0000-4000-8000-000000000002';
  const before = zTaskArchitectureStatus.parse(
    await (await page.request.get(`${root}/architecture`)).json(),
  );
  await page.goto(`/chats/${chatId ?? ''}`);
  await page.getByRole('button', { name: 'Предложить изменение', exact: true }).click();
  const picker = page.getByRole('group', { name: 'Основание и запрос изменения' });
  await picker
    .getByRole('textbox', { name: 'Запрос изменения', exact: true })
    .fill('Кому поручить дневную загрузку продаж? Обоснуй выбор и альтернативу.');
  const requirements = picker.getByRole('combobox', { name: 'Требование', exact: true });
  const label = await requirements.getByRole('option', { name: /^R-01 ·/ }).textContent();
  if (!label) throw new Error('The control requires R-01 from the accepted analysis.');
  await requirements.selectOption({ label });
  await picker
    .getByRole('combobox', { name: 'Логический вид' })
    .selectOption({ label: 'Компоненты отчётности' });
  await picker
    .getByRole('checkbox', { name: 'Использовать как основание для этого предложения' })
    .check();
  const startResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/chats/${chatId ?? ''}/proposals`) &&
      response.request().method() === 'POST',
  );
  await picker.getByRole('button', { name: 'Получить предложение', exact: true }).click();
  const started = zProposalReceipt.parse(await (await startResponse).json());
  await page.getByRole('button', { name: 'Предложить изменение', exact: true }).click();
  const card = page.locator(`#proposal-${started.proposal_id}`);
  await expect(card.getByRole('status').filter({ hasText: 'Нужно уточнение' })).toBeVisible();
  const blocked = zProposalView.parse(
    await (await page.request.get(`${root}/proposals/${started.proposal_id}`)).json(),
  );
  expect(blocked.candidate_digest).toBeNull();
  expect(blocked.actions).not.toContain('accept');
  await card.getByRole('button', { name: 'Проверить применимость ограничений' }).click();
  const review = card.getByRole('region', { name: 'Применимость ограничений', exact: true });
  const scope = review.getByRole('combobox', { name: 'Область условия' });
  await expect(scope).toHaveValue('unresolved');
  await expect(
    review.getByRole('button', { name: 'Сохранить решение о применимости' }),
  ).toBeDisabled();
  await review.screenshot({ path: info.outputPath('scope-unresolved.png') });
  await scope.selectOption('not_applicable');
  await review
    .getByRole('textbox', { name: 'Причина решения об области' })
    .fill('Хранение расчётов зарплаты не относится к назначению загрузчика продаж.');
  await review
    .getByRole('checkbox', { name: 'Я рассмотрел весь показанный каталог для этого назначения' })
    .check();
  const confirmationResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/proposals/${started.proposal_id}/applicability`) &&
      response.request().method() === 'POST',
  );
  await review.getByRole('button', { name: 'Сохранить решение о применимости' }).click();
  const confirmation = await confirmationResponse;
  expect(confirmation.status()).toBe(200);
  const ready = zProposalView.parse(await confirmation.json());
  expect(ready.status).toBe('ready');
  await expect(card.getByRole('status').filter({ hasText: 'Готово к рассмотрению' })).toBeVisible();
  await card.getByRole('button', { name: 'Проверить применимость ограничений' }).click();
  await expect(review.getByText(/Область подтвердил:/)).toBeVisible();
  await review.screenshot({ path: info.outputPath('scope-confirmed-ready.png') });
  const acceptResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/proposals/${started.proposal_id}/accept`) &&
      response.request().method() === 'POST',
  );
  await card.getByRole('button', { name: 'Принять в черновик', exact: true }).click();
  const acceptance = await acceptResponse;
  expect(acceptance.status()).toBe(200);
  const accepted = zProposalView.parse(await acceptance.json());
  expect(accepted.status).toBe('accepted');
  expect(accepted.accepted_version).toBe(ready.base_version + 1);
  const intermediate = zTaskArchitectureStatus.parse(
    await (await page.request.get(`${root}/architecture`)).json(),
  );
  expect(intermediate.observed_head).toBe(before.observed_head);
  const draft = zDraftView.parse(
    await (await page.request.get(`${root}/architecture-draft`)).json(),
  );
  expect(draft.version).toBe(accepted.accepted_version);
  const publication = card.getByRole('region', {
    name: `Публикация принятого черновика №${String(accepted.accepted_version)}`,
  });
  await publication.screenshot({ path: info.outputPath('accepted-before-publication.png') });
  await publication
    .getByRole('textbox', { name: 'Причина публикации', exact: true })
    .fill('Публикация отдельно принятого назначения после проверки области архитектором.');
  const publicationResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith('/architecture/publications') &&
      response.request().method() === 'POST',
  );
  await publication
    .getByRole('button', { name: `Опубликовать черновик №${String(accepted.accepted_version)}` })
    .click();
  const publishedResponse = await publicationResponse;
  expect(publishedResponse.status()).toBe(200);
  const published = zPublicationResult.parse(await publishedResponse.json());
  const commit = publication.getByText(`Git commit: ${published.commit_sha}`, { exact: true });
  await expect(commit).toBeHidden();
  const technical = publication.getByText('Технические сведения публикации', { exact: true });
  await technical.click();
  await expect(commit).toBeVisible();
  await technical.click();
  expect(published.commit_sha).not.toBe(before.observed_head);
  await publication.screenshot({ path: info.outputPath('published-separately.png') });
  await writeFile(
    info.outputPath('workflow.json'),
    JSON.stringify({ before, blocked, ready, accepted, intermediate, published }, null, 2),
  );
});
