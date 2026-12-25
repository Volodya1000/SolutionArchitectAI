import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import {
  zProjectSummary,
  zTaskSummary,
  zRepositoryHistory,
} from '../src/shared/api/generated/zod.gen';
import { defaultTaskId } from '../src/shared/api/scope/task-address';
import { fixtureId } from '../src/shared/api/resources/test-network-fixtures';

const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use({
  screenshot: 'off',
  trace: 'off',
  ...(executablePath ? { launchOptions: { executablePath } } : {}),
});
const head = 'a'.repeat(40);
const project = zProjectSummary.parse({
  project_id: fixtureId('repository-layout-project'),
  workspace_id: fixtureId('repository-layout-workspace'),
  title: 'Система формирования и передачи отчётности внешнему получателю',
  can_create_tasks: false,
});
const task = zTaskSummary.parse({
  title: 'Публикация архитектуры отчётности',
  binding: {
    task_id: defaultTaskId,
    project_id: project.project_id,
    workspace_id: project.workspace_id,
    repository_id: fixtureId('repository-layout'),
    branch_ref: `refs/heads/task/publikatsiya-arkhitektury-otchyotnosti-${defaultTaskId}`,
    base_main_sha: head,
    head_sha: head,
    git_state: 'ready',
  },
});
const history = zRepositoryHistory.parse({
  status: {
    binding: task.binding,
    observed_head: head,
    published_draft_version: null,
    published_head: null,
    draft_version: 2,
    draft_base: head,
    pending_operations: [],
  },
  observed_main_head: head,
  drafts: [2, 1].map((version) => ({
    version,
    base_head: head,
    model_digest: 'c'.repeat(64),
    valid: true,
    author_name: 'Архитектор',
    created_at: '2026-12-09T12:00:00Z',
  })),
  publications: [],
});

async function prepare(page: Page, path = '/repository'): Promise<void> {
  const responses: Readonly<Record<string, unknown>> = {
    '/api/projects': [project],
    [`/api/projects/${project.project_id}/tasks`]: [task],
    [`/api/tasks/${defaultTaskId}`]: task.binding,
    '/api/model/connection': {
      model: 'layout-readonly',
      endpoint: 'http://fake-llm:8000/v1',
      mode: 'fake',
      structured_mode: 'native_json_schema',
      config_digest: 'fixture',
    },
    '/api/preferences': { theme: 'light' },
    [`/api/tasks/${defaultTaskId}/architecture/history`]: history,
    [`/api/tasks/${defaultTaskId}/architecture/revisions/${head}/files`]: {
      revision: {
        kind: 'git',
        task_id: defaultTaskId,
        commit_sha: head,
        tree_sha: 'b'.repeat(40),
        model_digest: 'c'.repeat(64),
        artifact_version: '1',
      },
      files: [
        { path: 'model.json', content: '{"name":"Исторический снимок основной ветки"}' },
        { path: 'view-tree.json', content: '{"folders":[]}' },
      ],
    },
  };
  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route) => {
      const request = route.request();
      if (request.method() === 'PUT' && new URL(request.url()).pathname === '/api/preferences') {
        await route.fulfill({ json: request.postDataJSON() as unknown });
        return;
      }
      expect(request.method()).toBe('GET');
      const url = new URL(request.url());
      if (url.pathname.endsWith('/architecture/publication-review')) {
        const version = Number(url.searchParams.get('draft_version'));
        await route.fulfill({
          json: {
            task_id: defaultTaskId,
            draft_version: version,
            draft_base: head,
            draft_digest: 'c'.repeat(64),
            current_draft_version: 2,
            current_draft_base: head,
            current_draft_digest: 'c'.repeat(64),
            expected_head: head,
            head_model_digest: 'c'.repeat(64),
            requires_base_review: version !== 2,
            reviewed_diff_digest: String(version).repeat(64),
            diff: {
              from_sha: head,
              to_sha: 'c'.repeat(64),
              entities: [
                {
                  collection: 'objects',
                  id: fixtureId('schedule'),
                  change: 'changed',
                  fields: ['name'],
                },
                ...(version === 2
                  ? ['sources', 'requirements', 'decisions', 'checks', 'views'].map(
                      (collection) => ({
                        collection,
                        id: fixtureId(collection),
                        change: 'added',
                        fields: [],
                      }),
                    )
                  : []),
              ],
              files: [
                {
                  path: `objects/${fixtureId('schedule')}.json`,
                  change: 'changed',
                  before: JSON.stringify({ name: 'Загрузка справочника в 06:00 UTC' }),
                  after: JSON.stringify({ name: 'Загрузка справочника в 05:30 UTC' }),
                },
              ],
            },
          },
        });
        return;
      }
      const payload = responses[new URL(request.url()).pathname];
      expect(payload, url.pathname).toBeDefined();
      await route.fulfill({ json: payload });
    },
  );
  await page.goto(path);
  await expect(page.getByRole('heading', { name: 'Редакции задачи', exact: true })).toBeVisible();
}

test('mobile publication shows the action and the totals before expanding a large review', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await prepare(page, `/tasks/${defaultTaskId}/repository#publication`);
  const region = page.getByRole('region', { name: 'Публикация рабочей редакции' });
  await expect(region).toBeFocused();
  const totals = region.getByText('По категориям · Добавлено 5 · Изменено 1', { exact: true });
  await expect(totals).toBeVisible();
  const publish = region.getByRole('button', { name: 'Опубликовать редакцию' });
  await expect(publish).toBeInViewport({ ratio: 1 });
  await expect(publish).toBeDisabled();
  await totals.focus();
  await page.keyboard.press('Enter');
  const categories = region.getByRole('list', { name: 'Изменения по категориям' });
  await expect(categories.getByRole('listitem')).toHaveCount(6);
  await expect(categories.getByText('Представления')).toBeVisible();
  await page.keyboard.press('Enter');
  await expect(categories).toBeHidden();
  await expect(publish).toBeInViewport({ ratio: 1 });
  await expect(publish).toBeDisabled();
});

test('publication and immutable files stay readable with keyboard on desktop and narrow mobile in both themes', async ({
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
      await expect(page.getByRole('combobox', { name: 'Тема', exact: true })).toHaveValue(theme);
      const candidate = page.getByRole('combobox', { name: 'Кандидат на публикацию', exact: true });
      await candidate.selectOption('2');
      await candidate.selectOption('1');
      const changes = page.getByText('Рассмотреть изменения черновика №1', { exact: false });
      await changes.focus();
      await page.keyboard.press('Enter');
      const diff = page.getByRole('region', {
        name: 'Изменения черновика №1 относительно рабочей ветки',
        exact: true,
      });
      const fileChanges = diff.getByRole('article');
      await expect(
        fileChanges.getByText('Загрузка справочника в 06:00 UTC', { exact: true }),
      ).toBeVisible();
      await expect(
        fileChanges.getByText('Загрузка справочника в 05:30 UTC', { exact: true }),
      ).toBeVisible();
      await changes.focus();
      await page.keyboard.press('Enter');
      const confirmation = page.getByRole('checkbox', {
        name: 'Я рассмотрел изменения черновика №1 и последствия публикации',
        exact: true,
      });
      await confirmation.check();
      const reason = page.getByRole('textbox', { name: 'Причина публикации', exact: true });
      await reason.fill(
        'Фиксируем обоснованное решение об архитектуре формирования и передачи отчётов. '.repeat(4),
      );
      await reason.focus();
      await page.keyboard.press('Tab');
      await expect(
        page.getByRole('button', { name: 'Опубликовать редакцию', exact: true }),
      ).toBeFocused();
      const open = page.getByRole('button', {
        name: 'Открыть закреплённую базу main',
        exact: true,
      });
      await expect(open).toBeHidden();
      const branches = page.getByText('Ветки и состояние Git', { exact: true });
      await branches.focus();
      await page.keyboard.press('Enter');
      await expect(open).toBeVisible();
      await open.focus();
      await page.keyboard.press('Enter');
      const snapshot = page.getByRole('region', {
        name: 'Снимок Git · только чтение',
        exact: true,
      });
      await expect(snapshot).toBeVisible();
      const content = page.getByRole('textbox', { name: 'Содержимое model.json', exact: true });
      await expect(content).toHaveValue('{"name":"Исторический снимок основной ветки"}');
      await expect(content).toHaveAttribute('readonly', '');
      await branches.focus();
      await page.keyboard.press('Enter');
      for (const selector of ['html', 'main', '.repository-page']) {
        const dimensions = await page
          .locator(selector)
          .evaluate((element) => ({ content: element.scrollWidth, viewport: element.clientWidth }));
        expect(dimensions.content).toBeLessThanOrEqual(dimensions.viewport);
      }
      const accessibility = await new AxeBuilder({ page }).analyze();
      expect(accessibility.violations).toEqual([]);
    }
  }
  const menu = page.getByRole('button', { name: 'Меню', exact: true });
  await menu.focus();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog', { name: 'Меню', exact: true });
  await expect(
    dialog.getByRole('link', { name: 'Публикация и репозиторий', exact: true }),
  ).toHaveAttribute('aria-current', 'page');
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();
});
