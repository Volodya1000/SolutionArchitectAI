import { expect, test, type Page } from '@playwright/test';
import { responses, taskId } from './repository-readability-fixtures';

const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});

async function prepare(page: Page) {
  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route) => {
      const pathname = new URL(route.request().url()).pathname;
      const payload =
        pathname.endsWith('/documents') || pathname.endsWith('/extractions/history')
          ? pathname.endsWith('/documents')
            ? []
            : { items: [], has_more: false }
          : responses[pathname];
      if (payload === undefined) {
        await route.fulfill({ status: 404, json: { code: 'not_found' } });
        return;
      }
      await route.fulfill({ json: payload });
    },
  );
  await page.goto(`/tasks/${taskId}/repository`);
  await expect(
    page.getByRole('heading', { name: 'Публикация и репозиторий', exact: true }),
  ).toBeVisible();
}

test('loads documents on navigation, announces the wait and keeps chat code deferred', async ({
  page,
}) => {
  const scripts: string[] = [];
  const errors: string[] = [];
  page.on('request', (request) => {
    if (request.resourceType() === 'script') scripts.push(request.url());
  });
  page.on('pageerror', (error) => errors.push(error.message));
  await prepare(page);
  expect(scripts.some((url) => /\/assets\/(chat|documents)-/.test(url))).toBe(false);
  let release!: () => void;
  const waiting = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/assets/documents-*.js', async (route) => {
    await waiting;
    await route.continue();
  });
  try {
    await page.getByRole('link', { name: 'Документы', exact: true }).click();
    await expect(
      page.getByRole('status', { name: '' }).filter({ hasText: 'Загружаем раздел' }),
    ).toBeVisible();
  } finally {
    release();
  }
  await expect(page.getByRole('heading', { name: 'Документы', exact: true })).toBeVisible();
  expect(scripts.some((url) => /\/assets\/documents-/.test(url))).toBe(true);
  expect(scripts.some((url) => /\/assets\/chat-/.test(url))).toBe(false);
  expect(errors).toEqual([]);
});

test('shows recovery after a failed chunk and permits returning to an available route', async ({
  page,
}) => {
  await prepare(page);
  await page.route('**/assets/documents-*.js', (route) => route.abort('failed'));
  await page.evaluate(() => sessionStorage.setItem('draft:route-loading-test', 'saved draft'));
  await page.getByRole('link', { name: 'Документы', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Не удалось открыть раздел');
  await expect(page.getByRole('button', { name: 'Перезагрузить страницу' })).toBeVisible();
  await page.getByRole('link', { name: 'Публикация и репозиторий', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Публикация и репозиторий', exact: true }),
  ).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem('draft:route-loading-test'))).toBe(
    'saved draft',
  );
});
