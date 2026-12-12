import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import {
  zProjectSummary,
  zTaskSummary,
  zRepositoryHistory,
} from '../src/shared/api/generated/zod.gen';
import {
  createdAt,
  decisionId,
  decisionTitle,
  memoryEntry,
  memorySnapshot,
  rationale,
  secondChatId,
  taskId,
} from '../src/features/decision-memory/memory-test-fixtures';
import { historicalDecisionFixture } from '../src/features/decision-memory/memory-real-test-fixtures';

const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use({ ...(executablePath ? { launchOptions: { executablePath } } : {}) });
const project = zProjectSummary.parse({
  project_id: taskId,
  workspace_id: taskId,
  title: 'Система формирования и передачи отчётности внешнему получателю',
  can_create_tasks: false,
});
const task = zTaskSummary.parse({
  title: 'Решение о ежедневной загрузке полного справочника',
  binding: {
    task_id: taskId,
    project_id: taskId,
    workspace_id: taskId,
    repository_id: taskId,
    branch_ref: `refs/heads/task/${taskId}`,
    base_main_sha: null,
    head_sha: null,
    git_state: 'uninitialized',
  },
});
const history = zRepositoryHistory.parse({
  status: {
    binding: task.binding,
    observed_head: null,
    published_draft_version: null,
    published_head: null,
    draft_version: 2,
    draft_base: null,
    pending_operations: [],
  },
  observed_main_head: null,
  drafts: [2, 1].map((version) => ({
    version,
    base_head: null,
    model_digest: 'b'.repeat(64),
    valid: true,
    author_name: 'Архитектор',
    created_at: createdAt,
  })),
  publications: [],
});

async function prepare(page: Page) {
  const responses: Readonly<Record<string, unknown>> = {
    '/api/projects': [project],
    [`/api/projects/${taskId}/tasks`]: [task],
    [`/api/tasks/${taskId}`]: task,
    '/api/model/connection': {
      model: 'layout-readonly',
      endpoint: 'http://fake-llm:8000/v1',
      mode: 'fake',
      structured_mode: 'native_json_schema',
      output_limit: 6912,
      config_digest: 'fixture',
    },
    '/api/preferences': { theme: 'light' },
    [`/api/tasks/${taskId}/architecture/history`]: history,
  };
  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (request.method() === 'PUT' && url.pathname === '/api/preferences') {
        await route.fulfill({ json: request.postDataJSON() as unknown });
        return;
      }
      expect(request.method()).toBe('GET');
      if (url.pathname.includes('/decision-memory')) {
        const version = Number(url.searchParams.get('version') ?? '2');
        const snapshot = memorySnapshot(version);
        await route.fulfill({
          json: url.pathname.endsWith(decisionId)
            ? { ...snapshot, entry: memoryEntry(version) }
            : snapshot,
        });
        return;
      }
      const payload = responses[url.pathname];
      expect(payload, url.pathname).toBeDefined();
      await route.fulfill({ json: payload });
    },
  );
  await page.goto(`/decisions/${decisionId}?version=1&chat=${secondChatId}`);
  await expect(page.getByRole('heading', { name: decisionTitle, exact: true })).toBeVisible();
}

test('decision grounds keep names, readable content and keyboard access at desktop and mobile widths', async ({
  page,
}) => {
  await prepare(page);
  for (const viewport of [
    { width: 1440, height: 900 },
    { width: 390, height: 844 },
    { width: 360, height: 800 },
  ]) {
    await page.setViewportSize(viewport);
    for (const theme of ['light', 'dark']) {
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await expect(page.locator('html')).toHaveClass(theme === 'dark' ? 'dark' : '');
      const card = page.getByRole('article', { name: decisionTitle });
      await expect(card.getByRole('link', { name: 'Открыть источник' })).toHaveCSS(
        'background-color',
        theme === 'dark' ? 'rgb(34, 35, 46)' : 'rgb(255, 255, 255)',
      );
      await expect(
        card
          .getByRole('region', { name: 'Основание выбора' })
          .getByText(rationale, { exact: true }),
      ).toBeVisible();
      await expect(card.getByText(/^Component .*is responsible for requirement/u)).toBeHidden();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        viewport.width,
      );
      const box = await card.boundingBox();
      expect(box).not.toBeNull();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(viewport.width);
      expect((await new AxeBuilder({ page }).include('.memory-page').analyze()).violations).toEqual(
        [],
      );
    }
  }
  const original = page.getByRole('link', { name: 'Исходное обсуждение' });
  await original.focus();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: 'Обсудить', exact: true })).toBeFocused();
  await page.getByRole('combobox', { name: 'Редакция модели' }).selectOption('2');
  await expect(
    page
      .getByRole('region', { name: 'Основание выбора' })
      .getByText('Загружать справочник в 06:05 UTC', { exact: true }),
  ).toBeVisible();
  await page.goBack();
  await expect(
    page
      .getByRole('region', { name: 'Основание выбора' })
      .getByText('Загружать справочник в 06:00 UTC', { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page
      .getByRole('region', { name: 'Основание выбора' })
      .getByText('Загружать справочник в 06:00 UTC', { exact: true }),
  ).toBeVisible();
  expect(new URL(page.url()).searchParams.get('version')).toBe('1');
});

test('the reviewed persisted card has one requirement and one code in the visible DOM', async ({
  page,
}) => {
  await prepare(page);
  const detail = historicalDecisionFixture;
  await page.route(
    (url) => url.pathname.endsWith(`/decision-memory/${detail.entry.decision.id}`),
    async (route) => {
      await route.fulfill({ json: { ...detail, task_id: taskId } });
    },
  );
  await page.goto(`/decisions/${detail.entry.decision.id}?version=3`);
  const card = page.getByRole('article', { name: 'Загрузчик справочника подразделений' });
  await expect(card).toBeVisible();
  for (const width of [1440, 390, 360]) {
    await page.setViewportSize({ width, height: 900 });
    const text = await card.innerText();
    expect(text.match(/R-02/gu)).toHaveLength(1);
    expect(
      text.match(/Получать полный справочник подразделений каждый день в 06:00/gu),
    ).toHaveLength(1);
    expect(text).not.toContain('|');
    expect(text).not.toContain('Черновик');
    expect(text).not.toContain('Подтверждённая обязанность');
    await expect(card.getByRole('link', { name: 'Открыть источник' })).toHaveCount(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width,
    );
  }
  await expect(card.getByText(/^Component \[/u)).toBeHidden();
  await card.getByText('Исходная запись и история').click();
  await expect(card.getByText(/^Component \[/u)).toBeVisible();
});
