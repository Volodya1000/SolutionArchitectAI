import { expect, test, type Page } from '@playwright/test';
import { readClarifications, uploadTextAndAnalyze } from './clarification-helpers';

async function expectReadableLabels(page: Page) {
  for (const selector of ['.requirement-id', '.category-label']) {
    const labels = page.locator('.requirements-table ' + selector);
    await expect(labels).toHaveCount(2);
    for (const label of await labels.all()) {
      await expect(label).toBeVisible();
      const layout = await label.evaluate((element) => {
        const text = document.createRange();
        text.selectNodeContents(element);
        const cell = element.closest('td');
        return {
          lines: new Set([...text.getClientRects()].map((rect) => Math.round(rect.top))).size,
          fits: cell !== null && cell.scrollWidth <= cell.clientWidth + 1,
        };
      });
      expect(layout).toEqual({ lines: 1, fits: true });
    }
  }
}

test('the real register exposes search and scoped actions on the first desktop and mobile screen', async ({
  page,
}) => {
  test.setTimeout(120000);
  const { run, version, name } = await uploadTextAndAnalyze(
    page,
    Buffer.from(
      '[clarification:two] FR-отчёт. Архитектор открывает отчёт о продажах за выбранный день, видит подразделения и сумму по каждому подразделению.\n\nNFR-отклик. При нагрузке 20 пользователей система должна показывать отчёт не позднее пяти секунд, а уточнение ожидаемого профиля остаётся за владельцем продукта.',
    ),
  );
  const view = await readClarifications(page, run);
  expect(view.requirements).toHaveLength(2);
  for (const width of [1440, 390]) {
    for (const theme of ['light', 'dark']) {
      await page.setViewportSize({ width, height: 844 });
      await page.goto(`/requirements?run=${run}`);
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      const search = page.getByRole('searchbox', {
        name: /^Поиск требований в активной категории:/,
      });
      await expect(search).toBeVisible();
      await expectReadableLabels(page);
      const box = await search.boundingBox();
      expect(box).not.toBeNull();
      expect(box?.y).toBeLessThan(600);
      expect(box?.height).toBeGreaterThanOrEqual(40);
      const firstAction = page.getByRole('button', { name: 'Обсудить', exact: true }).first();
      const actionBox = await firstAction.boundingBox();
      expect(actionBox).not.toBeNull();
      expect(actionBox?.y).toBeLessThan(844);
      expect(
        await page
          .locator('html')
          .evaluate((element) => element.scrollWidth <= element.clientWidth),
      ).toBe(true);
      await page.getByRole('heading', { level: 1 }).click();
      await page.keyboard.press('/');
      await expect(search).toBeFocused();
      const category = page.getByRole('button', { name: 'Нефункциональные 1', exact: true });
      await category.click();
      await expect(category).toHaveAttribute('aria-pressed', 'true');
      await search.fill('20 пользователей');
      await expect(page.getByRole('table', { name: 'Кандидаты требований' })).toContainText(
        'NFR-отклик',
      );
      await expect(page).toHaveURL(
        (url) =>
          url.searchParams.get('category') === 'non_functional' &&
          url.searchParams.get('q') === '20 пользователей',
      );
      await expect(category).toHaveAttribute('aria-pressed', 'true');
      const address = page.url();
      await page.getByRole('link', { name: /^Подключение модели:/ }).click();
      await page.getByRole('button', { name: 'Назад', exact: true }).click();
      await expect(page).toHaveURL(address);
      await expect(search).toHaveValue('20 пользователей');
      await expect(category).toHaveAttribute('aria-pressed', 'true');
      const source = page.getByRole('link', { name: /^Открыть цитату(?: ·|$)/ });
      await expect(source).toHaveAttribute(
        'href',
        new RegExp(`version=${version.version_id}.*run=${run}`),
      );
      await source.click();
      const quote = page.getByRole('dialog', { name: 'Цитата из документа' });
      await expect(quote).toContainText('20 пользователей');
      await expect(page).toHaveURL(address);
      expect(await quote.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(
        true,
      );
      await page.keyboard.press('Escape');
      await expect(quote).toHaveCount(0);
      await expect(source).toBeFocused();
      await expect(search).toHaveValue('20 пользователей');
      await source.click();
      await quote.getByRole('link', { name: 'Открыть в документе' }).click();
      await expect(page.getByRole('region', { name: `${name} · v1`, exact: true })).toBeVisible();
      await expect(page.locator('.selected-fragment')).toContainText('20 пользователей');
      await page.reload();
      await page.getByRole('link', { name: 'Вернуться к требованию', exact: true }).focus();
      await page.keyboard.press('Enter');
      await expect(search).toHaveValue('20 пользователей');
      await expect(page.getByRole('row', { selected: true })).toBeFocused();
      await expect(page.getByRole('button', { name: 'Обсудить', exact: true })).toBeVisible();
    }
  }
  const requirement = view.requirements.find((item) => item.category === 'non_functional');
  if (!requirement) throw new Error('Expected the selected NFR');
  const discussion = page.waitForRequest(
    (request) => request.method() === 'POST' && request.url().endsWith('/discussions'),
  );
  const content = page.locator('.workspace-content');
  const discuss = page.getByRole('button', { name: 'Обсудить', exact: true });
  await discuss.scrollIntoViewIfNeeded();
  const scroll = await content.evaluate((node) => node.scrollTop);
  await discuss.click();
  const command: unknown = (await discussion).postDataJSON();
  expect(command).toMatchObject({
    subject: { kind: 'requirement', run_id: run, requirement_id: requirement.id },
  });
  await expect(page).toHaveURL(/\/chats\//);
  const chat = page.url();
  await page.getByRole('button', { name: 'Назад по истории' }).press('Enter');
  await expect(page.getByRole('searchbox', { name: /^Поиск требований/ })).toHaveValue(
    '20 пользователей',
  );
  await expect(page.getByRole('button', { name: 'Нефункциональные 1' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await expect(page.getByRole('row', { selected: true })).toBeFocused();
  await expect.poll(() => content.evaluate((node) => node.scrollTop)).toBe(scroll);
  await page.getByRole('button', { name: 'Вперёд по истории' }).press('Enter');
  await expect(page).toHaveURL(chat);
});
