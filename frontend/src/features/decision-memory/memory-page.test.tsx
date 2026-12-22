import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { TaskContext, createTaskScope } from '../../shared/api/scope/task-context';
import type { DecisionMemory } from '../../shared/api/resources/decision-memory';
import { DecisionMemoryPage } from './memory-page';
import { DecisionReturn, TaskMemoryLink } from './memory-links';
import { historicalDecisionFixture } from './memory-real-test-fixtures';
import {
  createdAt,
  decisionId,
  decisionTitle,
  documentVersionId,
  firstChatId,
  memoryEntry,
  memorySnapshot,
  messageId,
  rationale,
  secondChatId,
  taskId,
} from './memory-test-fixtures';

const server = setupServer(
  http.get('/api/tasks/:task/architecture/history', () =>
    HttpResponse.json({
      drafts: [1, 2].map((version) => ({
        version,
        base_head: null,
        model_digest: 'b'.repeat(64),
        valid: true,
        author_name: 'Архитектор',
        created_at: createdAt,
      })),
      publications: [],
      status: {
        binding: {
          task_id: taskId,
          workspace_id: taskId,
          repository_id: taskId,
          project_id: taskId,
          base_main_sha: null,
          branch_ref: `refs/heads/task/${taskId}`,
          git_state: 'uninitialized',
          head_sha: null,
        },
        draft_version: 2,
        draft_base: null,
        observed_head: null,
        published_draft_version: null,
        published_head: null,
        pending_operations: [],
      },
      observed_main_head: null,
    }),
  ),
  http.get('/api/tasks/:task/decision-memory', ({ request }) =>
    HttpResponse.json(
      memorySnapshot(Number(new URL(request.url).searchParams.get('version') ?? '2')),
    ),
  ),
  http.get('/api/tasks/:task/decision-memory/:decision', ({ request }) => {
    const snapshot = memorySnapshot(
      Number(new URL(request.url).searchParams.get('version') ?? '2'),
    );
    return HttpResponse.json({ ...snapshot, entry: snapshot.decisions[0] });
  }),
);

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function LocationView() {
  const location = useLocation();
  return (
    <>
      <DecisionReturn />
      <p>
        {location.pathname}
        {location.search}
        {location.hash}
      </p>
    </>
  );
}

function mount(path = `/decisions?version=1&chat=${secondChatId}`, cachedLatest?: DecisionMemory) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const scope = createTaskScope(taskId);
  if (cachedLatest) client.setQueryData([...scope.key, 'decision-memory', undefined], cachedLatest);
  render(
    <QueryClientProvider client={client}>
      <TaskContext value={scope}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/decisions" element={<DecisionMemoryPage />} />
            <Route path="/tasks/:task/decisions" element={<DecisionMemoryPage />} />
            <Route path="/tasks/:task/decisions/:decisionId" element={<DecisionMemoryPage />} />
            <Route path="/decisions/:decisionId" element={<DecisionMemoryPage />} />
            <Route path="/tasks/:task/chats/:chatId" element={<LocationView />} />
            <Route path="/tasks/:task/documents" element={<LocationView />} />
            <Route path="/chats/:chatId" element={<TaskMemoryLink chatId={secondChatId} />} />
          </Routes>
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
}

it('opens task memory from the second chat and pins the current revision', async () => {
  mount(`/chats/${secondChatId}`);
  await userEvent.click(screen.getByRole('link', { name: 'Открыть решения и основания' }));
  expect(await screen.findByRole('heading', { name: 'Решения' })).toBeVisible();
  expect(screen.getByRole('link', { name: 'Вернуться к обсуждению' })).toHaveAttribute(
    'href',
    `/tasks/${taskId}/chats/${secondChatId}`,
  );
});

it('shows the reviewed persisted record as a concise list row without repeated table prose', async () => {
  const entry = historicalDecisionFixture.entry;
  server.use(
    http.get('/api/tasks/:task/decision-memory', () =>
      HttpResponse.json({ ...memorySnapshot(3), decisions: [entry] }),
    ),
  );
  mount('/decisions?version=3');
  await screen.findByRole('link', { name: 'Загрузчик справочника подразделений' });
  const row = screen.getByRole('listitem');
  expect(row.textContent?.match(/R-02/gu)).toHaveLength(1);
  expect(
    row.textContent?.match(/Получать полный справочник подразделений каждый день в 06:00/gu),
  ).toHaveLength(1);
  expect(row.textContent).not.toContain('|');
  expect(row.textContent).not.toContain('Подтверждённая обязанность');
  expect(row.textContent).not.toContain('Черновик');
});

it('refreshes an unpinned visit before pinning a previously cached current revision', async () => {
  mount('/decisions', memorySnapshot(1));
  const decision = await screen.findByRole('link', { name: decisionTitle });
  expect(decision).toHaveAttribute('href', `/tasks/${taskId}/decisions/${decisionId}?version=2`);
  expect(await screen.findByRole('heading', { name: 'Решения' })).toBeVisible();
});

it('keeps original message, source fragment and return navigation on the selected revision', async () => {
  mount();
  await userEvent.click(await screen.findByRole('link', { name: decisionTitle }));
  expect(await screen.findByRole('heading', { name: 'Основание решения' })).toBeVisible();
  expect(screen.getByRole('heading', { name: decisionTitle })).toBeVisible();
  expect(
    within(screen.getByRole('region', { name: 'Основание выбора' })).getByText(rationale, {
      exact: true,
    }),
  ).toBeVisible();
  expect(screen.getByText(/^Component .*is responsible for requirement/u)).not.toBeVisible();
  expect(screen.queryByRole('heading', { name: 'Решения' })).not.toBeInTheDocument();
  expect(
    within(screen.getByRole('region', { name: 'Основание выбора' })).getByText(
      'Опрос продаж по HTTP потребовал бы отсутствующего интерфейса.',
    ),
  ).toBeVisible();
  expect(screen.queryByText('Требует пересмотра')).not.toBeInTheDocument();
  const source = screen.getByRole('link', { name: 'Открыть источник' });
  const sourceUrl = new URL(source.getAttribute('href')!, 'http://localhost');
  expect(sourceUrl.pathname).toBe(`/tasks/${taskId}/documents`);
  expect(Object.fromEntries(sourceUrl.searchParams)).toEqual({
    version: documentVersionId,
    fragment: 'a0000000-0000-4000-8000-000000000002',
    decision: decisionId,
    decisionVersion: '1',
    chat: secondChatId,
  });
  await userEvent.click(screen.getByRole('link', { name: 'Исходное обсуждение' }));
  expect(await screen.findByText(new RegExp(`#message-${messageId}$`))).toHaveTextContent(
    `/tasks/${taskId}/chats/${firstChatId}`,
  );
  await userEvent.click(screen.getByRole('link', { name: 'Вернуться к решению' }));
  expect(await screen.findByRole('heading', { name: 'Основание решения' })).toBeVisible();
  await userEvent.click(screen.getByRole('link', { name: 'Открыть источник' }));
  expect(await screen.findByRole('link', { name: 'Вернуться к решению' })).toHaveAttribute(
    'href',
    `/tasks/${taskId}/decisions/${decisionId}?version=1&chat=${secondChatId}`,
  );
});

it('reads the older decision when revision changes and preserves the selected second chat', async () => {
  mount(`/decisions/${decisionId}?version=2&chat=${secondChatId}`);
  expect(
    await screen.findByText('Загружать справочник в 06:05 UTC', { selector: 'p' }),
  ).toBeVisible();
  await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Редакция модели' }), '1');
  expect(
    await screen.findByText('Загружать справочник в 06:00 UTC', { selector: 'p' }),
  ).toBeVisible();
  expect(screen.getByRole('link', { name: 'Все решения' })).toHaveAttribute(
    'href',
    `/tasks/${taskId}/decisions?version=1&chat=${secondChatId}`,
  );
});

it('shows old missing message history without inventing a message link', async () => {
  const entry = memoryEntry();
  entry.origin = null;
  entry.missing_links = ['origin'];
  server.use(
    http.get('/api/tasks/:task/decision-memory/:decision', () =>
      HttpResponse.json({ ...memorySnapshot(), entry }),
    ),
  );
  mount(`/decisions/${decisionId}?version=1`);
  const card = await screen.findByRole('article', { name: decisionTitle });
  expect(within(card).getByText('Принято', { exact: true })).toBeVisible();
  expect(within(card).getByText(/Исходное сообщение не связано с этой записью/u)).toBeVisible();
  expect(within(card).queryByRole('link', { name: 'Исходное обсуждение' })).not.toBeInTheDocument();
  expect(within(card).getByRole('link', { name: 'История обсуждений' })).toBeVisible();
});

it('distinguishes an unaccepted hypothesis from the accepted choice', async () => {
  const entry = memoryEntry();
  entry.decision.status = 'proposed';
  entry.applicable = false;
  server.use(
    http.get('/api/tasks/:task/decision-memory/:decision', () =>
      HttpResponse.json({ ...memorySnapshot(), entry }),
    ),
  );
  mount(`/decisions/${decisionId}?version=1`);
  const card = await screen.findByRole('article', { name: decisionTitle });
  expect(within(card).getByText('Гипотеза · не принята')).toBeVisible();
  expect(within(card).getByText('Гипотеза ещё не принята архитектором.')).toBeVisible();
  expect(within(card).queryByText('Принято', { exact: true })).not.toBeInTheDocument();
});

it('guides a task without a model to the product entry point', async () => {
  server.use(
    http.get('/api/tasks/:task/decision-memory', () =>
      HttpResponse.json({ code: 'not_found', message: 'Not found' }, { status: 404 }),
    ),
  );
  mount('/decisions');
  expect(await screen.findByRole('heading', { name: 'Принятых решений пока нет' })).toBeVisible();
  expect(screen.getByRole('link', { name: 'Перейти к проектированию' })).toHaveAttribute(
    'href',
    `/tasks/${taskId}/proposals`,
  );
});

it('does not replace an unavailable historical decision with current data', async () => {
  server.use(
    http.get('/api/tasks/:task/decision-memory/:decision', () =>
      HttpResponse.json({ code: 'not_found', message: 'Not found' }, { status: 404 }),
    ),
  );
  mount(`/decisions/${decisionId}?version=1`);
  expect(
    await screen.findByRole('heading', { name: 'Решение или редакция недоступны' }),
  ).toBeVisible();
  expect(screen.getByText(/В выбранном черновике №1/)).toBeVisible();
  expect(screen.queryByRole('heading', { name: decisionTitle })).not.toBeInTheDocument();
});
