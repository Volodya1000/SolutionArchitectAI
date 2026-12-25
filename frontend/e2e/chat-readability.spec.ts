import { expect, test, type Page } from '@playwright/test';
import { expectModelActions } from './chat-helpers';
import { snapshotSchema } from '../src/shared/api/contracts/chat-contracts';
import { zDraftView, zProjectSummary, zTaskSummary } from '../src/shared/api/generated/zod.gen';
import { defaultTaskId } from '../src/shared/api/scope/task-address';
import {
  emptyChecks,
  emptyOverview,
  fixtureId,
} from '../src/shared/api/resources/test-network-fixtures';

const text =
  '| Требование | Время загрузки | Готовность | Источник | Формат |\n' +
  '| --- | --- | --- | --- | --- |\n' +
  '| R-02 | 06:05 UTC | 06:15 UTC | Справочник подразделений | UTF-8 |\n\n' +
  '`sales | directory`\n\n[Источник](/documents?version=source)\n\n' +
  '| R-02 | Получать справочник |\n\n' +
  '| Система продаж | Публикует события | Kafka |\n' +
  '| Система подразделений | Предоставляет справочник | HTTP/443 |';
const chatId = fixtureId('readable-chat');
const messageId = fixtureId('readable-answer');
const snapshot = snapshotSchema.parse({
  chat: {
    id: chatId,
    task_id: defaultTaskId,
    title:
      '| R-02 | Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15. Справочник должен ',
    pinned: false,
    title_state: 'manual',
    title_revision: 0,
    state: 'open',
    state_revision: 0,
    created_at: '2026-12-10T12:00:00Z',
  },
  messages: [
    {
      id: fixtureId('readable-question'),
      role: 'user',
      content: text,
      position: 1,
      incomplete: false,
    },
    { id: messageId, role: 'assistant', content: text, position: 2, incomplete: false },
  ],
  runs: [
    {
      id: fixtureId('readable-run'),
      chat_id: chatId,
      assistant_message_id: messageId,
      status: 'completed',
      sequence: 2,
      content: text,
      incomplete: false,
      error_code: null,
      model: 'historical/model-a',
      config_digest: 'readability-config',
      created_at: '2026-12-10T12:00:00Z',
    },
  ],
});

async function switchSketches(page: Page) {
  const input = page.getByRole('textbox', { name: 'Сообщение', exact: true });
  const flow = page.getByRole('button', { name: 'Эскиз потоков данных', exact: true });
  const calls = page.getByRole('button', { name: 'Эскиз взаимодействий', exact: true });
  const instruction = page.getByRole('textbox', { name: 'Что показать на эскизе', exact: true });
  await input.fill('Что обновилось в справочнике?');
  await page.getByRole('button', { name: 'Контекст и действия', exact: true }).press('Enter');
  await flow.press('Enter');
  await expect(input).toBeHidden();
  await expect(flow).toHaveAttribute('aria-expanded', 'true');
  await instruction.fill('Передача справочника');
  await calls.press('Enter');
  await expect(flow).toHaveAttribute('aria-expanded', 'false');
  await expect(calls).toHaveAttribute('aria-expanded', 'true');
  await expect(instruction).toHaveValue('');
  await instruction.fill('Запрос обновления');
  await flow.press('Enter');
  await expect(instruction).toHaveValue('Передача справочника');
  await page.getByRole('button', { name: 'Вернуться к сообщению', exact: true }).press('Enter');
  await expect(instruction).toBeHidden();
  await expect(input).toBeInViewport();
  await expect(input).toHaveValue('Что обновилось в справочнике?');
}

for (const [width, height, columns] of [
  [1440, 900, 2],
  [1024, 576, 4],
  [720, 450, 4],
  [390, 844, 2],
  [360, 844, 1],
  [320, 780, 1],
] as const) {
  test(`conversation actions and Markdown tables fit at ${width}px`, async ({ page }, testInfo) => {
    let empty = true;
    const project = zProjectSummary.parse({
      project_id: fixtureId('readability-project'),
      workspace_id: fixtureId('readability-workspace'),
      title: 'Проверка обсуждений',
      can_create_tasks: true,
    });
    const task = zTaskSummary.parse({
      title: 'Загрузка справочника',
      binding: {
        task_id: defaultTaskId,
        project_id: project.project_id,
        workspace_id: project.workspace_id,
        repository_id: fixtureId('readability-repository'),
        branch_ref: `refs/heads/task/${defaultTaskId}`,
        base_main_sha: null,
        head_sha: null,
        git_state: 'ready',
      },
    });
    const responses: Readonly<Record<string, unknown>> = {
      '/api/projects': [project],
      [`/api/projects/${project.project_id}/tasks`]: [task],
      '/api/preferences': { theme: 'light' },
      '/api/model/connection': {
        model: 'current/model-b',
        endpoint: 'http://fake-llm:8000/v1',
        mode: 'fake',
        structured_mode: 'native_json_schema',
        config_digest: 'fixture',
      },
      [`/api/tasks/${defaultTaskId}/overview`]: emptyOverview(defaultTaskId, task.title),
      [`/api/tasks/${defaultTaskId}/architecture-checks/runs`]: emptyChecks,
      [`/api/tasks/${defaultTaskId}/architecture-draft`]: zDraftView.parse({
        task_id: defaultTaskId,
        version: 1,
        last_valid_version: 1,
        raw_json: '{}',
        canonical_json: '{}',
        author_id: fixtureId('architect'),
        author_name: 'Архитектор',
        created_at: '2026-12-10T12:00:00Z',
        base_head: 'a'.repeat(40),
        validation: { valid: true, issues: [] },
        model: {
          workspace_id: project.workspace_id,
          name: task.title,
          check_report: { approval: {} },
          scope: null,
          analysis: null,
        },
      }),
      [`/api/tasks/${defaultTaskId}/diagram-sources`]: [
        {
          created_at: null,
          label: 'Сохранённая редакция',
          source: { kind: 'git', sha: 'a'.repeat(40) },
        },
      ],
      '/api/chats': [snapshot.chat],
      [`/api/chats/${chatId}`]: snapshot,
      [`/api/chats/${chatId}/discussion`]: null,
      [`/api/tasks/${defaultTaskId}/chats/${chatId}/diagrams`]: [],
      [`/api/tasks/${defaultTaskId}/chats/${chatId}/proposals`]: [],
      [`/api/tasks/${defaultTaskId}/chats/${chatId}/sketches`]: [],
    };
    await page.route(
      (url) => url.pathname.startsWith('/api/'),
      async (route) => {
        expect(route.request().method()).toBe('GET');
        const pathname = new URL(route.request().url()).pathname;
        if (empty && pathname.endsWith('/architecture-draft'))
          return route.fulfill({ status: 404 });
        if (empty && pathname.endsWith('/diagram-sources')) return route.fulfill({ json: [] });
        const response =
          empty && pathname === `/api/chats/${chatId}`
            ? { ...snapshot, messages: [], runs: [] }
            : responses[pathname];
        expect(response).toBeDefined();
        await route.fulfill({ json: response });
      },
    );
    await page.setViewportSize({ width, height });

    await page.goto(`/chats/${chatId}`);

    if (width < 500) {
      const input = page.getByRole('textbox', { name: 'Сообщение', exact: true });
      await expect(input).toBeVisible();
      const send = page.getByRole('button', { name: 'Отправить сообщение', exact: true });
      const bounds = (await send.boundingBox())!;
      expect(bounds.y + bounds.height).toBeLessThanOrEqual(height);
      await expect(page.getByText('Обсудим вашу архитектуру', { exact: true })).toBeHidden();
      await expect(page.getByRole('link', { name: 'Открыть решения и основания' })).toHaveCount(0);
      await page.getByRole('button', { name: 'Контекст и действия' }).click();
      await expect(page.getByRole('button', { name: 'Выбрать схему' })).toHaveCount(0);
      await page.getByRole('button', { name: 'Скрыть контекст' }).click();
      await input.focus();
      await page.keyboard.type('Первый вопрос по справочнику');
      await expect(input).toHaveValue('Первый вопрос по справочнику');
      await page.screenshot({ path: testInfo.outputPath(`empty-conversation-${width}.png`) });
    }
    empty = false;
    await page.reload();

    const heading = page.getByRole('heading', {
      name: 'R-02 · Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15. Справочник должен',
      exact: true,
    });
    await expect(heading).toBeVisible();
    if (width < 500) {
      const title = (await heading.boundingBox())!;
      expect(title.height).toBeLessThanOrEqual(40);
      expect(title.width).toBeGreaterThanOrEqual(width / 3);
      const model = page.getByRole('link', { name: /Подключение модели/ });
      await expect(model).toBeInViewport({ ratio: 1 });
      expect(await model.evaluate((link) => link.scrollWidth <= link.clientWidth)).toBe(true);
    }
    const history = page.getByRole('region', { name: 'История сообщений', exact: true });
    await expect(history.getByRole('table')).toHaveCount(6);
    expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBe(height);
    await expect
      .poll(() => history.evaluate((element) => element.clientHeight))
      .toBeGreaterThanOrEqual(200);
    expect((await history.boundingBox())!.y).toBeLessThan(width < 500 ? 280 : 230);
    await expect(
      history.getByRole('cell', { name: 'Получать справочник', exact: true }),
    ).toHaveCount(2);
    const protocol = history.getByRole('cell', { name: 'HTTP/443', exact: true });
    await expect(protocol).toHaveCount(2);
    for (const cell of await protocol.all()) {
      expect(
        await cell.evaluate((element) => {
          const range = document.createRange();
          range.selectNodeContents(element);
          return range.getClientRects().length;
        }),
      ).toBe(1);
    }
    await expect(history.getByText('sales | directory', { exact: true })).toHaveCount(2);
    await expect(
      page.getByRole('article', { name: 'Ответ ассистента' }).getByText('historical/model-a'),
    ).toBeVisible();
    await expect(history.getByRole('link', { name: 'Источник' }).first()).toHaveAttribute(
      'href',
      '/documents?version=source',
    );
    for (const region of await history.getByRole('region', { name: 'Таблица в сообщении' }).all()) {
      await region.focus();
      await expect(region).toBeFocused();
      expect(await region.evaluate((element) => element.clientWidth)).toBeLessThan(width);
    }
    const memory = page.getByRole('link', { name: 'Открыть решения и основания', exact: true });
    await memory.focus();
    await expect(memory).toBeFocused();
    await expect(memory).toHaveAttribute('href', `/decisions?chat=${chatId}`);
    await expect(page.getByRole('button', { name: 'Завершить тему', exact: true })).toBeVisible();
    if (width <= 1100) {
      await page.getByRole('button', { name: 'Контекст и действия' }).click();
      await expect(history).toBeHidden();
    }
    await expect(page.getByRole('button', { name: 'Выбрать схему', exact: true })).toBeVisible();
    await expect(
      page.getByRole('button', { name: 'Предложить изменение', exact: true }),
    ).toBeVisible();
    await expectModelActions(page, columns);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true,
    );
    await page.screenshot({ path: testInfo.outputPath('actions-' + width + '.png') });
    await page.getByRole('button', { name: 'Скрыть контекст' }).click();
    await expect(history).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Сообщение' })).toBeInViewport();
    await page.screenshot({ path: testInfo.outputPath(`conversation-${width}.png`) });
    await switchSketches(page);
    const input = page.getByRole('textbox', { name: 'Сообщение', exact: true });
    await input.fill('Проверить ограничения.\n'.repeat(10));
    await expect(page.getByRole('button', { name: 'Отправить сообщение' })).toBeInViewport({
      ratio: 1,
    });
    await expect(history).toBeInViewport({ ratio: 1 });
    expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBe(height);
  });
}
