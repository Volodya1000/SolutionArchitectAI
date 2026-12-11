import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { preferencesSchema } from '../src/shared/api/contracts/preferences';
import {
  extractionRetrySchema,
  type ExtractionRetryCommand,
} from '../src/shared/api/resources/extraction-retry';
import {
  extractionPath,
  responses,
  retryAvailable,
  retryTaskId,
  run,
} from './extraction-retry-fixtures';

const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});

async function capture(page: Page, name: string) {
  const directory = process.env['EXTRACTION_RETRY_SCREENSHOT_DIR'];
  if (!directory) return;
  await mkdir(directory, { recursive: true });
  await page.screenshot({ path: resolve(directory, `${name}.png`), animations: 'disabled' });
}

test('partial analysis has readable bounded retry controls in both themes and layouts and recovers a lost response', async ({
  page,
}) => {
  test.setTimeout(60000);
  const commands: ExtractionRetryCommand[] = [];
  let accepted: ExtractionRetryCommand | null = null;
  let limitReached = false;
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
      if (request.method() === 'POST' && pathname === `${extractionPath}/retry`) {
        const command = extractionRetrySchema.parse(request.postDataJSON());
        commands.push(command);
        if (!accepted) {
          accepted = command;
          await route.abort('failed');
          return;
        }
        expect(command).toEqual(accepted);
        await route.fulfill({
          status: 202,
          json: { ...accepted, run_id: run.id, retry_number: 1, status: 'queued' },
        });
        return;
      }
      expect(request.method()).toBe('GET');
      if (pathname === `${extractionPath}/status` && accepted) {
        await route.fulfill({ json: { ...run, status: 'running', error_code: null } });
        return;
      }
      if (pathname === `${extractionPath}/retry` && limitReached) {
        await route.fulfill({
          json: { ...retryAvailable, eligible: false, attempts_used: 2, reason: 'attempt_limit' },
        });
        return;
      }
      const payload = responses[pathname];
      expect(payload, pathname).toBeDefined();
      await route.fulfill({ json: payload });
    },
  );
  await page.goto(`/tasks/${retryTaskId}/requirements?run=${run.id}`);
  const retry = page.getByRole('region', { name: 'Продолжение незавершённого анализа' });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await expect(page.locator('html')).toHaveClass(theme === 'dark' ? 'dark' : '');
      await expect(page.getByText(/Неполное покрытие: 48 из 189/)).toBeVisible();
      await expect(page.getByText('Извлечение завершилось ошибкой', { exact: true })).toBeVisible();
      await expect(
        page.getByText('PDF: порядок текста и таблицы требуют ручной проверки по оригиналу.', {
          exact: true,
        }),
      ).toBeVisible();
      await expect(page.getByText('unknown_source_warning', { exact: true })).toBeHidden();
      await expect(page.getByRole('link', { name: 'Перейти к проектированию' })).toHaveCount(0);
      await expect(
        retry.getByRole('button', { name: 'Продолжить анализ · повтор 1 из 2' }),
      ).toBeEnabled();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      await retry.scrollIntoViewIfNeeded();
      await capture(page, `component-partial-retry-${width}-${theme}`);
      expect(
        (await new AxeBuilder({ page }).include('#conversation').analyze()).violations,
      ).toEqual([]);
    }
  }
  const technical = page.getByText('Технические сведения об анализе', { exact: true });
  await technical.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByText('unknown_source_warning', { exact: true })).toBeVisible();
  await expect(page.getByText(run.id, { exact: true }).filter({ visible: true })).toHaveCount(1);
  await technical.focus();
  await page.keyboard.press('Enter');
  await retry.getByRole('button', { name: 'Продолжить анализ · повтор 1 из 2' }).focus();
  await page.keyboard.press('Enter');
  const verify = retry.getByRole('button', { name: 'Проверить / повторить исходную команду' });
  await expect(verify).toBeEnabled();
  await retry.scrollIntoViewIfNeeded();
  await capture(page, 'component-uncertain-retry-390-dark');
  await page.reload();
  await expect(page.getByText('Выполняется извлечение…', { exact: true })).toBeVisible();
  await expect(verify).toBeEnabled();
  await verify.focus();
  await page.keyboard.press('Enter');
  await expect(retry.getByText(/Команда повтора №1 принята/)).toBeVisible();
  await expect(page.getByText('Извлечение завершено', { exact: true })).toHaveCount(0);
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  accepted = null;
  limitReached = true;
  await page.reload();
  await expect(retry.getByText(/Использованы оба разрешённых повтора/)).toBeVisible();
  await expect(retry.getByRole('button', { name: /Продолжить анализ/ })).toHaveCount(0);
  await retry.scrollIntoViewIfNeeded();
  await capture(page, 'component-limit-reached-390-dark');
});
