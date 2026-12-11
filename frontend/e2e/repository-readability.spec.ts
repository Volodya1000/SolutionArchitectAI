import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import {
  diagnostic,
  digest,
  head,
  receipt,
  responses,
  taskId,
} from './repository-readability-fixtures';

const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});

async function prepare(page: Page) {
  await page.addInitScript(({ key, value }) => sessionStorage.setItem(key, JSON.stringify(value)), {
    key: `repository-publication:${taskId}:outcome`,
    value: receipt,
  });
  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route) => {
      const request = route.request();
      const pathname = new URL(request.url()).pathname;
      if (request.method() === 'PUT' && pathname === '/api/preferences') {
        await route.fulfill({ json: request.postDataJSON() as unknown });
        return;
      }
      expect(request.method()).toBe('GET');
      const payload = responses[pathname];
      expect(payload, pathname).toBeDefined();
      await route.fulfill({ json: payload });
    },
  );
  await page.goto(`/tasks/${taskId}/repository`);
  await page.getByRole('button', { name: 'Рассмотреть новое основание черновика №2' }).click();
}

async function capture(page: Page, name: string) {
  const directory = process.env['REPOSITORY_SCREENSHOT_DIR'];
  if (!directory) return;
  await mkdir(directory, { recursive: true });
  await page.screenshot({ path: resolve(directory, `${name}.png`), animations: 'disabled' });
}

test('repository base and publication evidence stay readable with keyboard access in both themes and widths', async ({
  page,
}) => {
  await prepare(page);
  const base = page.getByRole('region', { name: 'Новое основание текущего черновика' });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await expect(page.locator('html')).toHaveClass(theme === 'dark' ? 'dark' : '');
      await expect(base.getByText('Опубликованная редакция №1', { exact: true })).toBeVisible();
      await expect(base.getByText(head, { exact: true })).toBeHidden();
      await expect(base.getByText(digest, { exact: true })).toBeHidden();
      await expect(page.getByText(`Основание сверки: ${diagnostic}`, { exact: true })).toBeHidden();
      const confirmation = page.getByText('Подтверждена публикация №1 в рабочей ветке.', {
        exact: true,
      });
      await expect(confirmation).not.toContainText(head);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      await base.scrollIntoViewIfNeeded();
      await capture(page, `component-base-${width}-${theme}`);
      const details = base.getByText('Технические сведения основания', { exact: true });
      await details.focus();
      await page.keyboard.press('Enter');
      await expect(base.getByText(head, { exact: true })).toBeVisible();
      await expect(base.getByText(digest, { exact: true })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      await details.scrollIntoViewIfNeeded();
      await capture(page, `component-base-details-${width}-${theme}`);
      await details.focus();
      await page.keyboard.press('Enter');
      await expect(base.getByText(head, { exact: true })).toBeHidden();
      const accept = base.getByRole('button', { name: 'Принять новое основание', exact: true });
      await expect(accept).toBeDisabled();
      await base.getByRole('checkbox').focus();
      await page.keyboard.press('Space');
      await expect(accept).toBeEnabled();
      await page.keyboard.press('Space');
      await expect(accept).toBeDisabled();
      expect(
        (await new AxeBuilder({ page }).include('.repository-page').analyze()).violations,
      ).toEqual([]);
    }
  }
  const publicationDetails = page.getByText('Технические сведения публикации', { exact: true });
  await publicationDetails.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByText(head, { exact: true }).filter({ visible: true })).toHaveCount(1);
  await publicationDetails.focus();
  await page.keyboard.press('Enter');
  await page
    .getByRole('listitem')
    .filter({ hasText: 'Предыдущая попытка публикации до сверки основания' })
    .getByText('Сведения об операции', { exact: true })
    .focus();
  await page.keyboard.press('Enter');
  await expect(page.getByText(`Основание сверки: ${diagnostic}`, { exact: true })).toBeVisible();
});
