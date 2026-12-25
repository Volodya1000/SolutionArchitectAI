import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page, type TestInfo } from '@playwright/test';
import { readClarifications, runStatus, uploadAndAnalyze } from './clarification-helpers';

test('the task overview opens its blocking question and keeps the answered analysis after reload', async ({
  page,
}, testInfo) => {
  test.setTimeout(120000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const { run } = await uploadAndAnalyze(page, 'incomplete');
  const before = await readClarifications(page, run);
  expect(before.questions).toHaveLength(1);
  const question = before.questions[0];
  if (!question) throw new Error('The incomplete BRD must produce one blocking question');
  expect(question).toMatchObject({ blocking: true, status: 'open' });

  await page.goto(`/?run=${run}`);
  await expect(
    page.getByRole('heading', { name: 'Обзор проектирования', exact: true }),
  ).toBeVisible();
  const analysis = page.getByRole('combobox', { name: 'Выбранный анализ', exact: true });
  await expect(analysis).toHaveValue(run);
  await expect(page.getByRole('link', { name: '1 открытый вопрос', exact: true })).toBeVisible();
  const answer = page.getByRole('link', { name: 'Ответить на вопрос', exact: true });
  const destination = await answer.getAttribute('href');
  if (!destination) throw new Error('The next action must link to the selected question');
  const questionUrl = new URL(destination, page.url());
  expect(questionUrl.pathname).toBe('/questions');
  expect(questionUrl.searchParams.get('run')).toBe(run);
  expect(questionUrl.searchParams.get('question')).toBe(question.id);

  await expect(page.getByText('Нужен ответ архитектора', { exact: true })).toHaveCount(1);
  await expect(page.getByRole('region', { name: 'Требует внимания' })).not.toContainText(
    question.text,
  );
  await captureOverviewLayouts(page, testInfo);
  await reachWithTab(page, answer);
  await expect(answer).toBeFocused();
  const outline = await answer.evaluate((link) => getComputedStyle(link).outlineWidth);
  expect(Number.parseFloat(outline)).toBeGreaterThan(0);
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(questionUrl.href);
  const card = page.getByRole('region', { name: question.text, exact: true });
  await expect(card).toBeFocused();
  await card
    .getByRole('textbox', { name: 'Ответ архитектора', exact: true })
    .fill('Отклонять запрос даты вне окна и показывать допустимый диапазон дат');
  await card.getByText('Добавить обоснование').click();
  await card
    .getByRole('textbox', { name: 'Основание ответа', exact: true })
    .fill('Решение архитектора по результатам рассмотрения исходного требования');
  await card.getByRole('button', { name: 'Сохранить ответ', exact: true }).click();
  await expect.poll(async () => (await runStatus(page, run)).status).toBe('completed');
  await expect(card.getByText('Добавил архитектор', { exact: true })).toBeVisible();

  const back = page.getByRole('link', {
    name: 'Вернуться к обзору проектирования',
    exact: true,
  });
  await expect(back).toHaveAttribute('href', `/?run=${run}`);
  await reachWithTab(page, back);
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(new URL(`/?run=${run}`, page.url()).href);
  await expect(analysis).toHaveValue(run);
  await expect(page.getByRole('link', { name: '0 открытых вопросов', exact: true })).toBeVisible();
  await expect(answer).toHaveCount(0);
  await assertNoHorizontalOverflow(page);

  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.reload();
  const stages = page.getByRole('region', { name: 'Ход проектирования' }).getByRole('listitem');
  await expect(stages).toHaveCount(4);
  await expect(stages.last()).toContainText('Спроектировать архитектуру');
  await expect(
    page.getByRole('link', { name: 'Открыть итоговые артефакты', exact: true }).first(),
  ).toBeVisible();
  await expect(stages.last()).toBeInViewport({ ratio: 1 });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(analysis).toHaveValue(run);
  await expect(page.getByRole('link', { name: '0 открытых вопросов', exact: true })).toBeVisible();
  await expect(answer).toHaveCount(0);
  await assertNoHorizontalOverflow(page);
  await page.screenshot({
    path: testInfo.outputPath('overview-390-dark-answered.png'),
  });
  const after = await readClarifications(page, run);
  expect(after.questions).toHaveLength(1);
  expect(after.questions[0]).toMatchObject({ id: question.id, status: 'answered' });
  expect(after.decisions).toHaveLength(1);
});

async function captureOverviewLayouts(page: Page, testInfo: TestInfo): Promise<void> {
  for (const viewport of [
    { width: 1440, height: 900 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(viewport);
    for (const theme of ['light', 'dark'] as const) {
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await expect(page.getByRole('combobox', { name: 'Тема', exact: true })).toHaveValue(theme);
      if (viewport.width === 390) await checkMobileMenuKeyboard(page);
      await assertNoHorizontalOverflow(page);
      const picker = page.getByRole('combobox', { name: 'Выбранный анализ', exact: true });
      const dateSize = await picker.evaluate((field) => getComputedStyle(field).fontSize);
      expect(Number.parseFloat(dateSize)).toBeGreaterThanOrEqual(14);
      const metrics = page.getByRole('navigation', { name: 'Показатели задачи' });
      const catalog = metrics.getByRole('link', { name: '7 видов артефактов' });
      expect(await catalog.evaluate((link) => link.scrollWidth <= link.clientWidth)).toBe(true);
      await page.getByRole('heading', { level: 1 }).scrollIntoViewIfNeeded();
      await page.screenshot({
        path: testInfo.outputPath(`overview-${viewport.width}-${theme}.png`),
      });
      const accessibility = await new AxeBuilder({ page }).analyze();
      expect(accessibility.violations).toEqual([]);
    }
  }
}

async function checkMobileMenuKeyboard(page: Page): Promise<void> {
  const menu = page.getByRole('button', { name: 'Меню', exact: true });
  await reachWithTab(page, menu);
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog', { name: 'Меню', exact: true });
  await expect(dialog).toBeVisible();
  await expect(
    dialog.getByRole('link', { name: 'Обзор проектирования', exact: true }),
  ).toHaveAttribute('aria-current', 'page');
  await expect(dialog.getByRole('button', { name: 'Закрыть меню', exact: true })).toBeFocused();
  await page.keyboard.press('Tab');
  const picker = dialog.getByRole('button', { name: /^Выбрать проект и задачу:/ });
  await expect(picker).toBeFocused();
  await page.keyboard.press('Enter');
  const projectDialog = dialog.getByRole('dialog', { name: 'Проект и задача', exact: true });
  await expect(projectDialog).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(projectDialog).toHaveCount(0);
  await expect(picker).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(
    dialog.getByRole('link', { name: 'Обзор проектирования', exact: true }),
  ).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(menu).toBeFocused();
}

async function reachWithTab(page: Page, target: Locator): Promise<void> {
  for (let attempt = 0; attempt < 40; attempt += 1) {
    await page.keyboard.press('Tab');
    if (await target.evaluate((element) => element === document.activeElement)) return;
  }
  await expect(target).toBeFocused();
}

async function assertNoHorizontalOverflow(page: Page): Promise<void> {
  for (const area of [page.locator('html'), page.getByRole('main')]) {
    const dimensions = await area.evaluate((element) => ({
      content: element.scrollWidth,
      viewport: element.clientWidth,
    }));
    expect(dimensions.content).toBeLessThanOrEqual(dimensions.viewport);
  }
}
