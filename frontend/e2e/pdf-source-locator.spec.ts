import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { preferencesSchema } from '../src/shared/api/contracts/preferences';
import { firstId, nextId, responses, runId, taskId, version } from './pdf-source-locator-fixtures';

const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});

test('saved PDF line links keep readable names, exact identity and keyboard return in both themes and widths', async ({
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
      const payload = responses[pathname];
      expect(payload, pathname).toBeDefined();
      await route.fulfill({ json: payload });
    },
  );
  const query = new URLSearchParams({ version: version.version_id, fragment: firstId, run: runId });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.goto(`/tasks/${taskId}/documents?${query.toString()}`);
      const selected = page.getByRole('article', { name: 'Страница 1 · строка 34', exact: true });
      await expect(selected).toBeFocused();
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await expect(page.locator('html')).toHaveClass(theme === 'dark' ? 'dark' : '');
      await expect(selected.getByText('Страница 1 · строка 34', { exact: true })).toBeVisible();
      await expect(selected.getByText('page/1/line/34', { exact: true })).toBeHidden();
      await expect(selected.getByText(firstId, { exact: true })).toBeHidden();
      const details = selected.getByText('Технические сведения фрагмента', { exact: true });
      await details.focus();
      await page.keyboard.press('Enter');
      await expect(selected.getByText('page/1/line/34', { exact: true })).toBeVisible();
      await expect(selected.getByText(firstId, { exact: true })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(
        900,
      );
      await details.focus();
      await page.keyboard.press('Enter');
      await page.getByText('Документ целиком', { exact: true }).focus();
      await page.keyboard.press('Enter');
      await page.getByRole('link', { name: 'Страница 1 · строка 35', exact: true }).focus();
      await page.keyboard.press('Enter');
      await expect(
        page.getByRole('article', { name: 'Страница 1 · строка 35', exact: true }),
      ).toBeFocused();
      await expect(page).toHaveURL(
        new RegExp(`version=${version.version_id}&fragment=${nextId}&run=${runId}`),
      );
      await page.goBack();
      await expect(selected).toBeFocused();
      await expect(page).toHaveURL(
        new RegExp(`version=${version.version_id}&fragment=${firstId}&run=${runId}`),
      );
      expect(
        (await new AxeBuilder({ page }).include('#conversation').analyze()).violations,
      ).toEqual([]);
    }
  }
});
