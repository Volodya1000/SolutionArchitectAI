import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import {
  extractionRetrySchema,
  type ExtractionRetryCommand,
} from '../src/shared/api/resources/extraction-retry';
import { fixtureId } from '../src/shared/api/resources/test-network-fixtures';
import { preferencesSchema } from '../src/shared/api/contracts/preferences';
import { failedReviewResponses, failedReviewRun } from './extraction-failed-review-fixtures';
import { retryTaskId } from './extraction-retry-fixtures';

test('failed question citation can be rebound with a reason and the exact command survives reload', async ({
  page,
}) => {
  test.setTimeout(60000);
  const source = {
    file_id: fixtureId('p03-file'),
    version_id: fixtureId('p03-version'),
    sha256: 'a'.repeat(64),
    fragment_id: fixtureId('p03-wrong-fragment'),
    locator: {
      kind: 'lines',
      start: 17,
      end: 17,
      section: 'Восстановление рабочего набора',
      path: '',
    },
    quote: 'После восстановления дождаться проверки рабочего набора перед началом обработки.',
    status: 'unverified',
    reason: 'quote_not_in_context',
  };
  const target = {
    ...source,
    fragment_id: fixtureId('p03-correct-fragment'),
    status: 'verified',
    reason: null,
    locator: { ...source.locator, start: 18, end: 18 },
  };
  const commands: ExtractionRetryCommand[] = [];
  let confirmed = false;
  let preferences = { theme: 'light' };
  const retryPath = `/api/tasks/${retryTaskId}/extractions/${failedReviewRun.id}/retry`;
  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route) => {
      const request = route.request();
      const pathname = new URL(request.url()).pathname;
      if (pathname === '/api/preferences') {
        if (request.method() === 'PUT')
          preferences = preferencesSchema.parse(request.postDataJSON());
        await route.fulfill({ json: preferences });
      } else if (pathname === retryPath && request.method() === 'POST') {
        const command = extractionRetrySchema.parse(request.postDataJSON());
        commands.push(command);
        if (commands.length === 1) await route.abort('failed');
        else {
          confirmed = true;
          await route.fulfill({
            status: 202,
            json: {
              operation_id: command.operation_id,
              expected_requests: command.expected_requests,
              run_id: failedReviewRun.id,
              retry_number: 1,
              status: 'queued',
            },
          });
        }
      } else if (pathname === retryPath) {
        await route.fulfill({
          json: {
            eligible: true,
            reason: null,
            attempts_used: 0,
            max_attempts: 2,
            expected_requests: 21,
            phase: 'clarifications',
            saved_requirements: 53,
            verified_requirements: 52,
            failure: {
              id: fixtureId('p03-failure'),
              stage: 'clarification_questions',
              requests: 21,
              source,
              matching_sources: [target],
            },
          },
        });
      } else {
        expect(request.method()).toBe('GET');
        const payload =
          confirmed && pathname.endsWith('/status')
            ? { ...failedReviewRun, status: 'running', error_code: null }
            : failedReviewResponses[pathname];
        expect(payload, pathname).toBeDefined();
        await route.fulfill({ json: payload });
      }
    },
  );
  await page.goto(`/tasks/${retryTaskId}/requirements?run=${failedReviewRun.id}`);
  const region = page.getByRole('region', { name: 'Продолжение незавершённого анализа' });
  const fragment = region.getByRole('combobox', { name: 'Правильный фрагмент' });
  await expect(region.getByText(/Кандидатов сохранено: 53/)).toBeVisible();
  await fragment.selectOption(target.fragment_id);
  await region
    .getByRole('textbox', { name: 'Причина исправления' })
    .fill('Сверена исходная редакция и соседний абзац');
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: width === 1440 ? 900 : 844 });
    for (const theme of ['light', 'dark']) {
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await fragment.scrollIntoViewIfNeeded();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      expect(
        (await new AxeBuilder({ page }).include('#conversation').analyze()).violations,
      ).toEqual([]);
      const directory = process.env['P03_SCREENSHOT_DIR'];
      if (directory) {
        await mkdir(directory, { recursive: true });
        await page.screenshot({
          path: resolve(directory, `component-correction-${width}-${theme}.png`),
        });
      }
    }
  }
  const save = region.getByRole('button', { name: 'Сохранить привязку и продолжить' });
  await save.focus();
  await page.keyboard.press('Enter');
  await expect(
    region.getByRole('button', { name: 'Проверить / повторить исходную команду' }),
  ).toBeEnabled();
  await page.reload();
  await page.getByRole('button', { name: 'Проверить / повторить исходную команду' }).click();
  await expect(page.getByText(/Команда повтора №1 принята/)).toBeVisible();
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  expect(commands[0]?.source_correction).toEqual({
    failure_id: fixtureId('p03-failure'),
    fragment_id: target.fragment_id,
    reason: 'Сверена исходная редакция и соседний абзац',
  });
});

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
      await expect(page.getByText(/Не удалось подтвердить основания результата/)).toBeVisible();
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
