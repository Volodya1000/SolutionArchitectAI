import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { webcrypto } from 'node:crypto';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import type {
  DraftPublicationReview,
  DraftView,
  ModelDiff,
  OperationView,
  PublicationResult,
  RepositoryHistory,
  RevisionFiles,
} from '../../shared/api/generated/types.gen';
import { zPublishDraft } from '../../shared/api/generated/zod.gen';
import { createTaskScope, TaskContext } from '../../shared/api/scope/task-context';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../shared/storage/session-storage';
import { Repository } from './repository';

const task = fixtureId('repository-task');
const head = 'a'.repeat(40);
const published = 'b'.repeat(40);
const canonical = '{}';
const digest = '44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a';
const history: RepositoryHistory = {
  status: {
    binding: {
      task_id: task,
      project_id: fixtureId('project'),
      workspace_id: fixtureId('workspace'),
      repository_id: fixtureId('repository'),
      branch_ref: `refs/heads/task/${task}`,
      base_main_sha: head,
      head_sha: head,
      git_state: 'ready',
    },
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
    model_digest: digest,
    valid: true,
    author_name: 'Архитектор',
    created_at: '2026-12-09T12:00:00Z',
  })),
  publications: [],
};
const draft: DraftView = {
  task_id: task,
  version: 2,
  canonical_json: canonical,
  raw_json: canonical,
  model: null,
  validation: { valid: true, issues: [], architecture_rules: 'not_checked', scope: 'structure' },
  last_valid_version: 2,
  base_head: head,
  author_id: fixtureId('actor'),
  author_name: 'Архитектор',
  created_at: '2026-12-09T12:00:00Z',
};
const files: RevisionFiles = {
  revision: {
    kind: 'git',
    task_id: task,
    commit_sha: head,
    tree_sha: 'c'.repeat(40),
    model_digest: digest,
    artifact_version: '1',
  },
  files: [
    { path: 'model.json', content: '{"name":"Исходная модель"}' },
    { path: 'view-tree.json', content: '{"folders":[]}' },
  ],
};
function receipt(operationId: string): PublicationResult {
  return {
    operation_id: operationId,
    task_id: task,
    draft_version: 2,
    commit_sha: published,
    tree_sha: 'd'.repeat(40),
    model_digest: digest,
  };
}
const entity = fixtureId('schedule-object');
const reviewDigest = 'd'.repeat(64);
const modelDiff: ModelDiff = {
  from_sha: head,
  to_sha: digest,
  entities: [{ collection: 'objects', id: entity, change: 'changed', fields: ['name'] }],
  files: [
    {
      path: `objects/${entity}.json`,
      change: 'changed',
      before: JSON.stringify({ id: entity, name: 'Загрузка в 06:00 UTC' }),
      after: JSON.stringify({ id: entity, name: 'Загрузка в 05:30 UTC' }),
    },
  ],
};
function review(version: number): DraftPublicationReview {
  return {
    task_id: task,
    draft_version: version,
    draft_base: head,
    draft_digest: digest,
    current_draft_version: 2,
    current_draft_base: head,
    current_draft_digest: digest,
    expected_head: head,
    head_model_digest: digest,
    diff: modelDiff,
    requires_base_review: version !== 2,
    reviewed_diff_digest: reviewDigest,
  };
}
const server = setupServer(
  http.get('/api/tasks/:task/architecture/publication-review', ({ request }) =>
    HttpResponse.json(review(Number(new URL(request.url).searchParams.get('draft_version')))),
  ),
  http.get('/api/tasks/:task/architecture/history', () => HttpResponse.json(history)),
  http.get('/api/tasks/:task/architecture', () => HttpResponse.json(history.status)),
  http.get('/api/tasks/:task/architecture-draft/revisions/:version', ({ params }) =>
    HttpResponse.json({ ...draft, version: Number(params.version) }),
  ),
  http.get('/api/tasks/:task/architecture/revisions/:sha/files', () => HttpResponse.json(files)),
);
beforeAll(() => {
  vi.stubGlobal('crypto', webcrypto);
  server.listen({ onUnhandledFrame: 'error' });
});
afterEach(() => {
  server.resetHandlers();
  sessionStore.remove(`repository-publication:${task}:pending`);
  sessionStore.remove(`repository-publication:${task}:outcome`);
  sessionStore.remove(`repository-reason:${task}`);
  sessionStore.remove(`repository-base:${task}`);
});
afterAll(() => {
  server.close();
  vi.unstubAllGlobals();
});
function mount() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TaskContext.Provider value={createTaskScope(task)}>
          <Repository />
        </TaskContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

it('opens old drafts and immutable allowlisted files without publishing them', async () => {
  const user = userEvent.setup();
  mount();
  expect(
    await screen.findByText(
      'Любую рабочую редакцию можно открыть и выбрать для публикации.',
      {},
      { timeout: 5000 },
    ),
  ).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Черновик №1' }));
  expect(await screen.findByRole('heading', { name: 'Черновик №1 · только чтение' })).toBeVisible();
  expect(await screen.findByLabelText('Содержимое draft-1.json')).toHaveValue('{}');
  await user.click(screen.getByRole('button', { name: 'Открыть закреплённую базу main' }));
  expect(await screen.findByLabelText('Содержимое model.json')).toHaveTextContent(
    'Исходная модель',
  );
  const snapshot = screen.getByRole('region', { name: 'Снимок Git · только чтение' });
  expect(within(snapshot).getByText(head)).not.toBeVisible();
  await user.click(within(snapshot).getByText('Контрольные суммы снимка'));
  expect(within(snapshot).getByText(head)).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'view-tree.json' }));
  expect(screen.getByLabelText('Содержимое view-tree.json')).toHaveValue('{"folders":[]}');
  expect(screen.getByRole('button', { name: 'Опубликовать редакцию' })).toBeDisabled();
});

it('recovers a lost publication response with the original operation id and reason', async () => {
  const commands: ReturnType<typeof zPublishDraft.parse>[] = [];
  server.use(
    http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
      const command = zPublishDraft.parse(await request.json());
      commands.push(command);
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json(receipt(command.operation_id));
    }),
    http.get(
      '/api/tasks/:task/architecture/operations/:operation',
      () => new HttpResponse(null, { status: 404 }),
    ),
  );
  const user = userEvent.setup();
  mount();
  await screen.findByText(
    'Любую рабочую редакцию можно открыть и выбрать для публикации.',
    {},
    { timeout: 5000 },
  );
  await user.type(screen.getByLabelText('Причина публикации'), 'Фиксируем решение архитектора');
  await user.click(
    await screen.findByRole('checkbox', {
      name: 'Я рассмотрел изменения черновика №2 и последствия публикации',
    }),
  );
  await user.click(screen.getByRole('button', { name: 'Опубликовать редакцию' }));
  const retry = await screen.findByRole('button', { name: 'Проверить / повторить публикацию' });
  await waitFor(() => expect(retry).toBeEnabled());
  await user.click(retry);
  expect(await screen.findByText('Подтверждена публикация №2 в рабочей ветке.')).toBeVisible();
  expect(screen.getByText(published, { exact: true })).not.toBeVisible();
  await user.click(screen.getByText('Технические сведения публикации'));
  expect(screen.getByText(published, { exact: true })).toBeVisible();
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  expect(commands[0]).toMatchObject({
    draft_version: 2,
    expected_head: head,
    reason: 'Фиксируем решение архитектора',
  });
});

it('explains observed versus recorded HEAD divergence and blocks a new publication', async () => {
  server.use(
    http.get('/api/tasks/:task/architecture/history', () =>
      HttpResponse.json({ ...history, status: { ...history.status, observed_head: published } }),
    ),
  );
  mount();
  const alert = await screen.findByRole('alert');
  expect(within(alert).getByText('Требуется сверка Git и журнала')).toBeVisible();
  expect(alert).toHaveTextContent('отличается от сохранённого');
  expect(alert).toHaveTextContent('Восстановите разрешённую базу');
  expect(screen.getByRole('button', { name: 'Опубликовать редакцию' })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Опубликовать редакцию' })).toHaveAccessibleDescription(
    'Рабочая ветка изменилась. Сверьте её состояние с журналом операций.',
  );
});

it('shows loading and a useful empty state before any accepted revision exists', async () => {
  server.use(
    http.get('/api/tasks/:task/architecture/history', () =>
      HttpResponse.json({
        ...history,
        status: { ...history.status, draft_version: null },
        drafts: [],
      }),
    ),
  );
  mount();
  expect(screen.getByRole('status')).toHaveTextContent('Загружаем редакции');
  expect(await screen.findByRole('heading', { name: 'Нужна рабочая редакция' })).toBeVisible();
  expect(screen.getByRole('link', { name: 'К требованиям' })).toHaveAttribute(
    'href',
    `/tasks/${task}/requirements`,
  );
  expect(screen.getByRole('button', { name: 'Опубликовать редакцию' })).toBeDisabled();
});

it('offers a refresh when repository history cannot be read', async () => {
  server.use(
    http.get(
      '/api/tasks/:task/architecture/history',
      () => new HttpResponse(null, { status: 503 }),
    ),
  );
  mount();
  expect(await screen.findByRole('alert')).toHaveTextContent('Не удалось прочитать репозиторий');
  expect(screen.getByRole('button', { name: 'Обновить' })).toBeEnabled();
  expect(screen.queryByRole('button', { name: 'Опубликовать редакцию' })).not.toBeInTheDocument();
});

it('refuses files returned for a different SHA instead of replacing the selected history', async () => {
  server.use(
    http.get('/api/tasks/:task/architecture/revisions/:sha/files', () =>
      HttpResponse.json({
        ...files,
        revision: { ...files.revision, commit_sha: published },
        files: [{ path: 'model.json', content: 'Подменённый снимок' }],
      }),
    ),
  );
  const user = userEvent.setup();
  mount();
  await user.click(await screen.findByRole('button', { name: 'Открыть закреплённую базу main' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Снимок недоступен или не прошёл проверку',
  );
  expect(screen.queryByDisplayValue('Подменённый снимок')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Повторить чтение снимка' })).toBeEnabled();
});

it('shows reconciliation evidence without treating the planned SHA as a successful publication', async () => {
  const operationId = fixtureId('uncertain-publication');
  server.use(
    http.get('/api/tasks/:task/architecture/history', () =>
      HttpResponse.json({
        ...history,
        status: {
          ...history.status,
          binding: { ...history.status.binding, git_state: 'reconciliation_required' },
          pending_operations: [operationId],
        },
        publications: [
          {
            observed_head: published,
            reason: 'Публикуем решение на прежней базе',
            author_name: 'Архитектор',
            created_at: '2026-12-09T12:00:00Z',
            operation: {
              operation_id: operationId,
              task_id: task,
              draft_version: 2,
              expected_head: head,
              stage: 'git_prepared',
              outcome: 'pending',
              recovery_status: 'reconciliation_required',
              inputs_ready: true,
              planned_sha: 'f'.repeat(40),
              result: null,
              error: null,
              diagnostic: 'Task branch was moved externally',
              operation_url: `/api/tasks/${task}/architecture/operations/${operationId}`,
            },
          },
        ],
      }),
    ),
  );
  mount();
  expect(await screen.findByText(/Нужна сверка Git с журналом/)).toBeVisible();
  expect(screen.getByText('Основание сверки: Task branch was moved externally')).not.toBeVisible();
  expect(screen.getByText('Commit не подтверждён')).not.toBeVisible();
  await userEvent.click(screen.getByText('Сведения об операции'));
  expect(screen.getByText('Commit не подтверждён')).toBeVisible();
  expect(screen.getByText('Основание сверки: Task branch was moved externally')).toBeVisible();
  expect(screen.getByText('Запланированный commit')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Открыть снимок №2' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Опубликовать редакцию' })).toBeDisabled();
});

it('keeps a restored publication diagnostic available without exposing its technical identifiers', async () => {
  const operationId = fixtureId('failed-publication');
  const diagnostic = `Task branch moved to ${published}; operation ${operationId}`;
  const outcome: OperationView = {
    operation_id: operationId,
    task_id: task,
    draft_version: 2,
    expected_head: head,
    stage: 'completed',
    outcome: 'conflict',
    recovery_status: 'ready',
    inputs_ready: true,
    planned_sha: null,
    result: null,
    error: {
      code: 'publication_head_mismatch',
      message: diagnostic,
      operation_id: operationId,
      status_code: 409,
      issues: [],
    },
    diagnostic,
    operation_url: `/api/tasks/${task}/architecture/operations/${operationId}`,
  };
  sessionStore.set(`repository-publication:${task}:outcome`, JSON.stringify(outcome));
  mount();
  expect(await screen.findByRole('alert')).toHaveTextContent('Публикация не завершена');
  expect(screen.getByText(diagnostic, { exact: true })).not.toBeVisible();
  await userEvent.click(screen.getByText('Техническая диагностика публикации'));
  expect(screen.getByText(diagnostic, { exact: true })).toBeVisible();
});

it('replaces an uncertain network error with the confirmed journal receipt after polling', async () => {
  server.use(
    http.post('/api/tasks/:task/architecture/publications', () => HttpResponse.error()),
    http.get('/api/tasks/:task/architecture/operations/:operation', ({ params }) => {
      const operationId = String(params.operation);
      return HttpResponse.json({
        operation_id: operationId,
        task_id: task,
        draft_version: 2,
        expected_head: head,
        stage: 'completed',
        outcome: 'succeeded',
        recovery_status: 'ready',
        inputs_ready: true,
        planned_sha: published,
        result: receipt(operationId),
        error: null,
        diagnostic: null,
        operation_url: `/api/tasks/${task}/architecture/operations/${operationId}`,
      });
    }),
  );
  const user = userEvent.setup();
  mount();
  await screen.findByText(
    'Любую рабочую редакцию можно открыть и выбрать для публикации.',
    {},
    { timeout: 5000 },
  );
  await user.type(screen.getByLabelText('Причина публикации'), 'Фиксируем проверенную редакцию');
  await user.click(
    await screen.findByRole('checkbox', {
      name: 'Я рассмотрел изменения черновика №2 и последствия публикации',
    }),
  );
  await user.click(screen.getByRole('button', { name: 'Опубликовать редакцию' }));
  expect(await screen.findByText('Подтверждена публикация №2 в рабочей ветке.')).toBeVisible();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: 'Проверить / повторить публикацию' }),
  ).not.toBeInTheDocument();
});

it('publishes the explicitly reviewed historical snapshot while preserving the newer draft', async () => {
  const commands: ReturnType<typeof zPublishDraft.parse>[] = [];
  server.use(
    http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
      const command = zPublishDraft.parse(await request.json());
      commands.push(command);
      return HttpResponse.json({
        ...receipt(command.operation_id),
        draft_version: command.draft_version,
      });
    }),
  );
  const user = userEvent.setup();
  mount();
  const candidate = await screen.findByRole('combobox', { name: 'Кандидат на публикацию' });
  await user.selectOptions(candidate, '1');
  expect(await screen.findByText('Вы публикуете прошлую редакцию №1')).toBeVisible();
  expect(screen.getByText(/Черновик №2 сохранится без изменений/)).toBeVisible();
  await user.click(screen.getByText(/Рассмотреть изменения черновика №1/));
  const diff = await screen.findByRole('region', {
    name: 'Изменения черновика №1 относительно рабочей ветки',
  });
  const change = within(diff).getByRole('article');
  expect(within(change).getByText('Загрузка в 06:00 UTC')).toBeVisible();
  expect(within(change).getByText('Загрузка в 05:30 UTC')).toBeVisible();
  expect(
    within(diff).getByRole('button', { name: /Загрузка в 05:30 UTC/, pressed: true }),
  ).toBeVisible();
  await user.type(
    screen.getByLabelText('Причина публикации'),
    'Сначала фиксируем исходное решение',
  );
  const publish = screen.getByRole('button', { name: 'Опубликовать редакцию' });
  expect(publish).toBeDisabled();
  await user.click(
    screen.getByRole('checkbox', {
      name: 'Я рассмотрел изменения черновика №1 и последствия публикации',
    }),
  );
  await user.click(publish);
  expect(await screen.findByText('Подтверждена публикация №1 в рабочей ветке.')).toBeVisible();
  expect(commands).toHaveLength(1);
  expect(commands[0]).toMatchObject({
    draft_version: 1,
    expected_head: head,
    selection: {
      expected_current_version: 2,
      selected_draft_digest: digest,
      reviewed_diff_digest: reviewDigest,
    },
  });
  expect(screen.getByRole('button', { name: 'Черновик №2' })).toBeVisible();
});

it('requires another explicit review when the selected draft changes', async () => {
  const user = userEvent.setup();
  mount();
  await user.type(
    await screen.findByLabelText('Причина публикации'),
    'Фиксируем выбранную редакцию',
  );
  await user.click(
    await screen.findByRole('checkbox', {
      name: 'Я рассмотрел изменения черновика №2 и последствия публикации',
    }),
  );
  expect(screen.getByRole('button', { name: 'Опубликовать редакцию' })).toBeEnabled();
  await user.selectOptions(screen.getByRole('combobox', { name: 'Кандидат на публикацию' }), '1');
  expect(
    await screen.findByRole('checkbox', {
      name: 'Я рассмотрел изменения черновика №1 и последствия публикации',
    }),
  ).not.toBeChecked();
  expect(screen.getByRole('button', { name: 'Опубликовать редакцию' })).toBeDisabled();
  expect(screen.getByLabelText('Причина публикации')).toHaveValue('Фиксируем выбранную редакцию');
});

it('показывает адрес публикации и называет каждое недостающее подтверждение рядом с кнопкой', async () => {
  const user = userEvent.setup();
  mount();
  const confirmed = await screen.findByRole('checkbox', {
    name: /Я рассмотрел изменения черновика №2/,
  });
  const publish = screen.getByRole('button', { name: 'Опубликовать редакцию' });
  expect(publish).toBeDisabled();
  expect(publish).toHaveAccessibleDescription(
    'Просмотрите изменения, поставьте флажок и укажите причину публикации.',
  );
  const impact = screen.getByRole('group', { name: 'Что изменится при публикации' });
  expect(impact).toHaveTextContent('в рабочей Git-ветке задачи');
  expect(impact).not.toHaveTextContent(task);
  expect(impact).toHaveTextContent(
    'Основная ветка main и сохранённые черновики останутся без изменений.',
  );
  expect(impact).toHaveTextContent('09.12.2026');
  expect(impact).toHaveTextContent('Архитектор');
  expect(impact).not.toHaveTextContent(head);
  await user.click(confirmed);
  expect(publish).toHaveAccessibleDescription('Укажите причину публикации.');
  await user.type(screen.getByLabelText('Причина публикации'), 'Зафиксировать новую схему');
  expect(publish).toBeEnabled();
  expect(publish).not.toHaveAccessibleDescription();
  await user.click(confirmed);
  expect(publish).toBeDisabled();
  expect(publish).toHaveAccessibleDescription(
    'Просмотрите изменения и поставьте флажок подтверждения.',
  );
});

it('группирует весь набор изменений и не показывает ID файлов в сводке', async () => {
  const entities: ModelDiff['entities'] = [
    ...modelDiff.entities,
    { collection: 'requirements', id: fixtureId('one'), change: 'added', fields: [] },
    { collection: 'requirements', id: fixtureId('two'), change: 'added', fields: [] },
    { collection: 'requirements', id: fixtureId('three'), change: 'changed', fields: ['status'] },
    { collection: 'checks', id: fixtureId('four'), change: 'deleted', fields: [] },
  ];
  server.use(
    http.get('/api/tasks/:task/architecture/publication-review', () =>
      HttpResponse.json({
        ...review(2),
        diff: { ...modelDiff, entities },
      }),
    ),
  );
  mount();
  const summary = await screen.findByRole('list', { name: 'Изменения по категориям' });
  const groups = within(summary).getAllByRole('listitem');
  expect(groups).toHaveLength(3);
  expect(groups[0]).toHaveTextContent('Объекты');
  expect(groups[0]).toHaveTextContent('Изменено 1');
  expect(groups[1]).toHaveTextContent('Требования');
  expect(groups[1]).toHaveTextContent('Добавлено 2 · Изменено 1');
  expect(groups[2]).toHaveTextContent('Проверки');
  expect(groups[2]).toHaveTextContent('Удалено 1');
  expect(summary).not.toHaveTextContent(entity);
});

it('refuses a publication review for another digest or current version', async () => {
  server.use(
    http.get('/api/tasks/:task/architecture/publication-review', () =>
      HttpResponse.json({ ...review(2), draft_digest: 'f'.repeat(64), current_draft_version: 3 }),
    ),
  );
  mount();
  expect(await screen.findByRole('alert')).toHaveTextContent('Состояние задачи изменилось');
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Опубликовать редакцию' })).toBeDisabled();
});

it('recovers the historical command after reopening with a different current draft', async () => {
  const commands: ReturnType<typeof zPublishDraft.parse>[] = [];
  let advanced = false;
  server.use(
    http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
      const command = zPublishDraft.parse(await request.json());
      commands.push(command);
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json({ ...receipt(command.operation_id), draft_version: 1 });
    }),
    http.get(
      '/api/tasks/:task/architecture/operations/:operation',
      () => new HttpResponse(null, { status: 404 }),
    ),
    http.get('/api/tasks/:task/architecture/history', () =>
      HttpResponse.json(
        advanced
          ? {
              ...history,
              status: { ...history.status, draft_version: 3 },
              drafts: [{ ...history.drafts[0], version: 3 }, ...history.drafts],
            }
          : history,
      ),
    ),
  );
  const user = userEvent.setup();
  const first = mount();
  await user.selectOptions(
    await screen.findByRole('combobox', { name: 'Кандидат на публикацию' }),
    '1',
  );
  await user.click(
    await screen.findByRole('checkbox', {
      name: 'Я рассмотрел изменения черновика №1 и последствия публикации',
    }),
  );
  await user.type(screen.getByLabelText('Причина публикации'), 'Неизменяемая историческая команда');
  await user.click(screen.getByRole('button', { name: 'Опубликовать редакцию' }));
  await screen.findByRole('button', { name: 'Проверить / повторить публикацию' });
  first.unmount();
  advanced = true;
  mount();
  const retry = await screen.findByRole('button', { name: 'Проверить / повторить публикацию' });
  await waitFor(() => expect(retry).toBeEnabled());
  await user.click(retry);
  expect(await screen.findByText('Подтверждена публикация №1 в рабочей ветке.')).toBeVisible();
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
});

it('reviews the preserved draft on the published base and recovers the same base acceptance command', async () => {
  const commands: unknown[] = [];
  const rebased = { ...draft, version: 3, base_head: published };
  let accepted = false;
  const status = {
    ...history.status,
    binding: { ...history.status.binding, head_sha: published },
    observed_head: published,
    published_head: published,
    published_draft_version: 1,
  };
  server.use(
    http.get('/api/tasks/:task/architecture/history', () =>
      HttpResponse.json({
        ...history,
        status: accepted ? { ...status, draft_version: 3, draft_base: published } : status,
        drafts: accepted
          ? [{ ...history.drafts[0], version: 3, base_head: published }, ...history.drafts]
          : history.drafts,
      }),
    ),
    http.get('/api/tasks/:task/architecture-draft/base-review', () =>
      HttpResponse.json({
        task_id: task,
        draft_version: 2,
        old_base: head,
        new_head: published,
        draft_digest: digest,
        head_model_digest: digest,
        diff: { ...modelDiff, from_sha: published },
        reviewed_diff_digest: reviewDigest,
      }),
    ),
    http.get('/api/tasks/:task/architecture/publication-review', ({ request }) => {
      const version = Number(new URL(request.url).searchParams.get('draft_version'));
      return HttpResponse.json({
        ...review(version),
        expected_head: published,
        current_draft_version: accepted ? 3 : 2,
        draft_base: accepted ? published : head,
        current_draft_base: accepted ? published : head,
        diff: { ...modelDiff, from_sha: published },
      });
    }),
    http.post('/api/tasks/:task/architecture-draft/accept-base', async ({ request }) => {
      commands.push(await request.json());
      accepted = true;
      return commands.length === 1 ? HttpResponse.error() : HttpResponse.json(rebased);
    }),
  );
  const user = userEvent.setup();
  const first = mount();
  await user.click(
    await screen.findByRole('button', { name: 'Рассмотреть новое основание черновика №2' }),
  );
  const base = screen.getByRole('region', { name: 'Новое основание текущего черновика' });
  expect(
    await within(base).findByRole('region', { name: 'Исправление черновика №2 на новой базе' }),
  ).toBeVisible();
  expect(within(base).getByRole('button', { name: 'Принять новое основание' })).toBeDisabled();
  await user.click(
    within(base).getByRole('checkbox', {
      name: 'Я рассмотрел diff и принимаю новое основание текущего черновика',
    }),
  );
  await user.click(within(base).getByRole('button', { name: 'Принять новое основание' }));
  await screen.findByRole('button', { name: 'Проверить / повторить принятие базы' });
  first.unmount();
  mount();
  await user.click(
    await screen.findByRole('button', { name: 'Проверить / повторить принятие базы' }),
  );
  expect(await screen.findByText(/Основание принято. Создан черновик №3/)).toBeVisible();
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  expect(commands[0]).toMatchObject({
    expected_version: 2,
    old_base: head,
    new_head: published,
    reviewed_diff_digest: reviewDigest,
  });
  expect(screen.getByRole('combobox', { name: 'Кандидат на публикацию' })).toHaveValue('3');
  expect(screen.getByRole('button', { name: 'Опубликовать редакцию' })).toBeDisabled();
  let correctionPublished = false;
  const correctedHead = 'e'.repeat(40);
  server.use(
    http.get('/api/tasks/:task/architecture', () =>
      HttpResponse.json({ ...status, draft_version: 3, draft_base: published }),
    ),
    http.get('/api/tasks/:task/architecture/history', () =>
      HttpResponse.json({
        ...history,
        status: {
          ...status,
          draft_version: 3,
          draft_base: published,
          ...(correctionPublished
            ? {
                binding: { ...status.binding, head_sha: correctedHead },
                observed_head: correctedHead,
                published_head: correctedHead,
                published_draft_version: 3,
              }
            : {}),
        },
        drafts: [{ ...history.drafts[0], version: 3, base_head: published }, ...history.drafts],
      }),
    ),
    http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
      const command = zPublishDraft.parse(await request.json());
      correctionPublished = true;
      return HttpResponse.json({
        ...receipt(command.operation_id),
        draft_version: 3,
        commit_sha: correctedHead,
      });
    }),
  );
  await user.click(
    await screen.findByRole('checkbox', {
      name: 'Я рассмотрел изменения черновика №3 и последствия публикации',
    }),
  );
  await user.type(
    screen.getByLabelText('Причина публикации'),
    'Публикуем рассмотренное исправление',
  );
  await user.click(screen.getByRole('button', { name: 'Опубликовать редакцию' }));
  expect(await screen.findByText('Подтверждена публикация №3 в рабочей ветке.')).toBeVisible();
  await waitFor(() =>
    expect(
      screen.queryByRole('region', { name: 'Новое основание текущего черновика' }),
    ).not.toBeInTheDocument(),
  );
});

it('keeps the selected historical version and reason when the server rejects an outdated review', async () => {
  const commands: ReturnType<typeof zPublishDraft.parse>[] = [];
  server.use(
    http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
      commands.push(zPublishDraft.parse(await request.json()));
      return HttpResponse.json(
        { code: 'publication_review_conflict', message: 'Review changed' },
        { status: 409 },
      );
    }),
  );
  const user = userEvent.setup();
  mount();
  await user.selectOptions(
    await screen.findByRole('combobox', { name: 'Кандидат на публикацию' }),
    '1',
  );
  await user.click(
    await screen.findByRole('checkbox', {
      name: 'Я рассмотрел изменения черновика №1 и последствия публикации',
    }),
  );
  await user.type(screen.getByLabelText('Причина публикации'), 'Сохраняем исходное решение');
  await user.click(screen.getByRole('button', { name: 'Опубликовать редакцию' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Изменения или состояние задачи изменились после рассмотрения',
  );
  expect(screen.getByRole('combobox', { name: 'Кандидат на публикацию' })).toHaveValue('1');
  expect(screen.getByLabelText('Причина публикации')).toHaveValue('Сохраняем исходное решение');
  expect(screen.queryByText(/Подтверждена публикация/)).not.toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: 'Проверить / повторить публикацию' }),
  ).not.toBeInTheDocument();
  expect(commands).toHaveLength(1);
  await user.click(screen.getByText(/Рассмотреть изменения черновика №1/));
  await user.click(screen.getByRole('button', { name: 'Обновить рассмотренный diff' }));
  expect(
    screen.getByRole('checkbox', {
      name: 'Я рассмотрел изменения черновика №1 и последствия публикации',
    }),
  ).not.toBeChecked();
});

it('shows a normal published state without proposing another base acceptance for that same draft', async () => {
  server.use(
    http.get('/api/tasks/:task/architecture/history', () =>
      HttpResponse.json({
        ...history,
        status: {
          ...history.status,
          binding: { ...history.status.binding, head_sha: published },
          observed_head: published,
          published_head: published,
          published_draft_version: 2,
        },
      }),
    ),
  );
  mount();
  expect(await screen.findByText('Черновик №2 опубликован в рабочей ветке.')).toBeVisible();
  expect(
    screen.queryByRole('region', { name: 'Новое основание текущего черновика' }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByText(/Рабочая ветка изменилась после создания редакции/),
  ).not.toBeInTheDocument();
  expect(screen.getByLabelText('Причина публикации')).toBeDisabled();
});
