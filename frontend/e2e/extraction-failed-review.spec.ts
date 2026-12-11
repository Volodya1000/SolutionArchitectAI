import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { preferencesSchema } from '../src/shared/api/contracts/preferences';
import { failedReviewResponses, failedReviewRun } from './extraction-failed-review-fixtures';
import { retryTaskId } from './extraction-retry-fixtures';

const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});

test('all source fragments with a failed review remain readable inside the viewport with keyboard access to all candidates', async ({
  page,
}) => {
  test.setTimeout(60000);
  let preferences = { theme: 'light' };
  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route) => {
      const request = route.request();
      const pathname = new URL(request.url()).pathname;
      if (pathname === '/api/preferences') {
        if (request.method() === 'PUT')
          preferences = preferencesSchema.parse(request.postDataJSON());
        await route.fulfill({ json: preferences });
        return;
      }
      expect(request.method()).toBe('GET');
      const payload = failedReviewResponses[pathname];
      expect(payload, pathname).toBeDefined();
      await route.fulfill({ json: payload });
    },
  );
  await page.goto(`/tasks/${retryTaskId}/requirements?run=${failedReviewRun.id}`);
  await expect(page.getByRole('tab', { name: 'Требования 53' })).toBeVisible();
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await expect(page.locator('html')).toHaveClass(theme === 'dark' ? 'dark' : '');
      const dimensions = await page.evaluate(() => ({
        viewport: window.innerHeight,
        document: document.documentElement.scrollHeight,
        main: document.querySelector('main')?.getBoundingClientRect().height,
        workspace: document.querySelector('.workspace-content')?.getBoundingClientRect().height,
      }));
      expect(dimensions.document, JSON.stringify(dimensions)).toBeLessThanOrEqual(
        dimensions.viewport,
      );
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      await expect(page.getByText(/Все 189 фрагментов источников обработаны/u)).toBeVisible();
      await expect(page.getByText(/Неполное покрытие: 189 из 189/)).toHaveCount(0);
      await expect(page.getByText('Извлечение завершилось ошибкой', { exact: true })).toBeVisible();
      await expect(
        page.getByText(/Не удалось подтвердить цитаты по исходному тексту/),
      ).toBeVisible();
      await expect(page.getByText(/проверено 58 из 189 фрагментов/)).toBeVisible();
      await expect(page.getByText(/Этот запуск не поддерживает повтор/)).toBeVisible();
      await expect(page.getByRole('button', { name: /Продолжить анализ/ })).toHaveCount(0);
      const area = page.getByRole('region', { name: 'Рабочая область требований', exact: true });
      await area.focus();
      await page.keyboard.press('End');
      await expect.poll(() => area.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
      const last = page.getByRole('row').filter({ hasText: 'Синтетический кандидат 53:' });
      await last.getByRole('button', { name: 'Обсудить', exact: true }).focus();
      await expect(last.getByRole('button', { name: 'Обсудить', exact: true })).toBeFocused();
      const lastAction = last.getByRole('button', { name: 'Обсудить', exact: true });
      await expect
        .poll(async () => {
          const box = await lastAction.boundingBox();
          return box!.y + box!.height;
        })
        .toBeLessThanOrEqual(900);
      const bounds = await lastAction.boundingBox();
      expect(bounds!.y).toBeGreaterThanOrEqual(60);
      expect(bounds!.y + bounds!.height).toBeLessThanOrEqual(900);
      expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(
        900,
      );
      expect(await page.evaluate(() => window.scrollY)).toBe(0);
      await area.focus();
      await page.keyboard.press('Home');
      await expect.poll(() => area.evaluate((element) => element.scrollTop)).toBe(0);
      expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(
        900,
      );
      expect(
        (await new AxeBuilder({ page }).include('#conversation').analyze()).violations,
      ).toEqual([]);
    }
  }
});
