import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import { webcrypto } from 'node:crypto';
import type {
  RepositoryHistory,
  DraftView,
  RevisionFiles,
  PublicationResult,
} from '../../shared/api/generated/types.gen';
import { zPublishDraft } from '../../shared/api/generated/zod.gen';
import { fixtureId } from '../../shared/api/test-network-fixtures';
import { TaskContext, createTaskScope } from '../../shared/api/task-context';
import { sessionStore } from '../../shared/ui/session-storage';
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
const server = setupServer(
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
    await screen.findByText('Исторический · только чтение', {}, { timeout: 5000 }),
  ).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Открыть №1' }));
  expect(await screen.findByRole('heading', { name: 'Черновик №1 · только чтение' })).toBeVisible();
  expect(await screen.findByLabelText('Содержимое draft-1.json')).toHaveValue('{}');
  await user.click(screen.getByRole('button', { name: 'Открыть закреплённую базу main' }));
  expect(await screen.findByLabelText('Содержимое model.json')).toHaveTextContent(
    'Исходная модель',
  );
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
  await screen.findByText('Исторический · только чтение', {}, { timeout: 5000 });
  await user.type(screen.getByLabelText('Причина публикации'), 'Фиксируем решение архитектора');
  await user.click(screen.getByRole('button', { name: 'Опубликовать редакцию' }));
  const retry = await screen.findByRole('button', { name: 'Проверить / повторить публикацию' });
  await waitFor(() => expect(retry).toBeEnabled());
  await user.click(retry);
  expect(await screen.findByText(/Подтверждена публикация №2:/)).toHaveTextContent(published);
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
  expect(
    await screen.findByText('Основание сверки: Task branch was moved externally'),
  ).toBeVisible();
  expect(screen.getByText('Commit не подтверждён')).toBeVisible();
  expect(screen.getByText('Запланированный commit')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Открыть снимок №2' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Опубликовать редакцию' })).toBeDisabled();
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
  await screen.findByText('Исторический · только чтение', {}, { timeout: 5000 });
  await user.type(screen.getByLabelText('Причина публикации'), 'Фиксируем проверенную редакцию');
  await user.click(screen.getByRole('button', { name: 'Опубликовать редакцию' }));
  expect(await screen.findByText(/Подтверждена публикация №2:/)).toHaveTextContent(published);
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: 'Проверить / повторить публикацию' }),
  ).not.toBeInTheDocument();
});
