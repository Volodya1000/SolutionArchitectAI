import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { clarificationSchema } from '../src/shared/api/resources/clarifications';
import { questionLink, readClarifications, uploadTextAndAnalyze } from './clarification-helpers';

test('a source panel uses the server scope and keeps another requirement assumption and risk out', async ({
  page,
}) => {
  test.setTimeout(90000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const firstCondition = 'Первое условие. [clarification:two]';
  const { run, version } = await uploadTextAndAnalyze(
    page,
    Buffer.from(`${firstCondition}\n\nВторое условие.`),
  );
  const view = await readClarifications(page, run);
  const [selected, unrelated] = view.questions;
  const source = selected?.sources[0];
  if (!selected || !unrelated || !source) throw new Error('Expected two source-bound questions');
  expect(source.quote).toBe('Первое условие. ');
  expect(unrelated.sources[0]?.fragment_id).not.toBe(source.fragment_id);
  await page.getByRole('tab', { name: /^Уточнения / }).click();
  await questionLink(page, unrelated).click();
  const card = page.locator(`#question-${unrelated.id}`);
  await card
    .getByRole('textbox', { name: 'Ответ архитектора', exact: true })
    .fill('Допущение другого требования');
  await card.getByText('Добавить обоснование').click();
  await card
    .getByRole('textbox', { name: 'Основание ответа', exact: true })
    .fill('Временное решение');
  await card.getByLabel('Принять как допущение', { exact: true }).check();
  for (const [label, value] of [
    ['Ответственный', 'Архитектор'],
    ['Условие проверки', 'До реализации'],
    ['Последствия', 'Риск другого требования'],
    ['Способ снижения риска', 'Проверка'],
  ])
    await card.getByRole('textbox', { name: label!, exact: true }).fill(value!);
  await card.getByRole('button', { name: 'Принять допущение', exact: true }).click();
  await expect.poll(async () => (await readClarifications(page, run)).decisions.length).toBe(1);
  await page.goto(
    `/documents?version=${version.version_id}&fragment=${source.fragment_id}&run=${run}`,
  );
  await page
    .locator('.selected-fragment')
    .getByRole('button', { name: 'Обсудить', exact: true })
    .click();
  await expect(page).toHaveURL(/\/chats\//);
  const chatPath = new URL(page.url()).pathname;
  const response = await page.request.get(`/api${chatPath}/discussion/clarifications`);
  expect(response.ok()).toBe(true);
  const payload: unknown = await response.json();
  const scoped = clarificationSchema.parse(payload);
  expect(scoped.questions.map((question) => question.id)).toEqual([selected.id]);
  expect(scoped.risks).toHaveLength(0);
  const panel = page.getByRole('complementary', { name: 'Предмет и источники обсуждения' });
  const panelBounds = await panel.boundingBox();
  const composer = page.getByRole('textbox', { name: 'Сообщение', exact: true });
  await expect(composer).toBeVisible();
  const composerBounds = await composer.boundingBox();
  if (!panelBounds || !composerBounds) throw new Error('Subject and composer must be visible');
  // #40 places the source beside the conversation on the right on a wide screen.
  expect(panelBounds.x).toBeGreaterThanOrEqual(composerBounds.x + composerBounds.width - 1);
  expect(panelBounds.width).toBeGreaterThanOrEqual(300);
  expect(panelBounds.width).toBeLessThanOrEqual(480);
  expect(composerBounds.width).toBeGreaterThanOrEqual(320);
  expect(composerBounds.y).toBeLessThan(panelBounds.y + panelBounds.height);
  expect(composerBounds.y + composerBounds.height).toBeGreaterThan(panelBounds.y);
  await expect(panel).toBeInViewport({ ratio: 0.99 });
  await expect(composer).toBeInViewport({ ratio: 0.99 });
  await panel.getByText('Предмет, источники и уточнения', { exact: true }).click();
  await expect(panel.locator(`#question-${selected.id}`)).toBeVisible();
  await expect(panel.locator(`#question-${unrelated.id}`)).toHaveCount(0);
  await expect(panel.getByText('Допущение другого требования', { exact: true })).toHaveCount(0);
  await expect(panel.getByText('Риск другого требования', { exact: true })).toHaveCount(0);
  const answer = panel.getByRole('textbox', { name: 'Ответ архитектора', exact: true });
  await expect(answer).toHaveCount(1);
  await answer.focus();
  await page.setViewportSize({ width: 440, height: 900 });
  await expect(answer).toBeFocused();
  await expect(answer).toBeVisible();
  await expect(composer).toBeHidden();
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(composer).toBeVisible();
  const pinned = panel.locator('.discussion-source').first();
  await pinned.getByText('Оригинал цитаты', { exact: true }).click();
  await expect(pinned.locator('pre')).toHaveText(firstCondition);
  const address = new URL(
    (await pinned
      .getByRole('link', { name: 'Открыть источник', exact: true })
      .getAttribute('href')) ?? '',
    page.url(),
  );
  expect(address.searchParams.get('version')).toBe(version.version_id);
  expect(address.searchParams.get('fragment')).toBe(source.fragment_id);
  await pinned.getByText('Оригинал цитаты', { exact: true }).click();
  await panel.getByText('Предмет, источники и уточнения', { exact: true }).click();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await assertMobileDiscussionLayout(page);
});

async function assertMobileDiscussionLayout(page: Page) {
  const panel = page.getByRole('complementary', { name: 'Предмет и источники обсуждения' });
  const composer = page.getByRole('textbox', { name: 'Сообщение', exact: true });
  for (const width of [440, 360]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(composer).toBeVisible();
    await composer.scrollIntoViewIfNeeded();
    await expect(composer).toBeInViewport();
    const history = page.getByRole('region', { name: 'История сообщений' });
    const historyBounds = await history.boundingBox();
    if (!historyBounds) throw new Error('Message history must remain available');
    expect(historyBounds.height).toBeGreaterThan(0);
    expect(historyBounds.height).toBeLessThan(100);
    await history.focus();
    await expect(history).toBeFocused();
    await expect(
      page.getByRole('button', { name: 'Отправить сообщение', exact: true }),
    ).toBeInViewport();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    await expect(panel).toBeHidden();
    await page.getByRole('button', { name: 'Контекст и действия', exact: true }).click();
    await expect(panel).toBeInViewport();
    await expect(composer).toBeHidden();
    await page.getByRole('button', { name: 'Скрыть контекст', exact: true }).click();
    await expect(composer).toBeInViewport();
  }
}
