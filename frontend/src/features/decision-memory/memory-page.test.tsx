import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { TaskContext, createTaskScope } from '../../shared/api/scope/task-context';
import type { DecisionMemory } from '../../shared/api/resources/decision-memory';
import { emptyOverview } from '../../shared/api/resources/test-network-fixtures';
import { DecisionMemoryPage } from './memory-page';
import { DecisionReturn, TaskMemoryLink } from './memory-links';
import { historicalDecisionFixture } from './memory-real-test-fixtures';
import {
  analyzed,
  changedFile,
  firstText,
  overview,
  savedChoice,
  secondText,
  storedFile,
} from './basis-test-fixtures';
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
  http.get('/api/tasks/:task/overview', () => HttpResponse.json(emptyOverview(taskId, 'Задача'))),
  http.get('/api/tasks/:task/documents/:file/versions', () => HttpResponse.json([])),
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

it('preserves the full title and searches by words after the first hundred characters', async () => {
  const entry = memoryEntry();
  entry.display_title =
    'Вызов из публичного интерфейса к каталогу проходит через сервис получения карточки, ' +
    'который обращается к внешнему каталогу через порт 8443.';
  server.use(
    http.get('/api/tasks/:task/decision-memory', () =>
      HttpResponse.json({ ...memorySnapshot(), decisions: [entry] }),
    ),
  );
  mount();
  await userEvent.type(await screen.findByRole('searchbox'), '8443');
  expect(screen.getByRole('link', { name: entry.display_title })).toBeVisible();
  expect(screen.getByRole('link', { name: 'Открыть обоснование' })).toHaveAttribute(
    'href',
    '/tasks/' + taskId + '/decisions/' + decisionId + '?version=1&chat=' + secondChatId,
  );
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

it('distinguishes a newer file from an unrelated analysis, compares codes and links the right review', async () => {
  const otherFile = {
    ...changedFile,
    original_name: 'BRD-05.md',
    file_id: '91000000-0000-4000-8000-000000000001',
  };
  const original = analyzed(storedFile, firstText);
  const latest = analyzed(otherFile, secondText);
  const otherVersion = {
    ...otherFile,
    version_id: '50000000-0000-4000-8000-000000000099',
    uploaded_at: createdAt,
  };
  server.use(
    http.get('/api/tasks/:task/decision-memory/:decision', () => HttpResponse.json(savedChoice())),
    http.get('/api/tasks/:task/overview', () =>
      HttpResponse.json(overview(original.id, latest.id)),
    ),
    http.get('/api/tasks/:task/extractions/:id', ({ params }) =>
      HttpResponse.json(params.id === latest.id ? latest : original),
    ),
    http.get('/api/tasks/:task/documents/:file/versions', ({ params }) =>
      HttpResponse.json(
        params.file === otherFile.file_id ? [otherFile, otherVersion] : [storedFile],
      ),
    ),
  );
  mount('/decisions/' + decisionId + '?version=2');
  const source = within(await screen.findByRole('region', { name: 'Актуальность оснований' }));
  expect(await source.findByText('Источники решения · BRD-04.md · v1')).toBeVisible();
  expect(
    await source.findByRole('link', { name: 'Последний анализ · BRD-05.md · v2' }),
  ).toHaveAttribute('href', '/tasks/' + taskId + '/requirements?run=' + latest.id);
  expect(source.getByText(/Модель опирается на другой анализ/u)).toBeVisible();
  expect(source.queryByText(/более новая версия/u)).not.toBeInTheDocument();
  expect(source.queryByText('Нужна проверка')).not.toBeInTheDocument();
  await userEvent.click(source.getByText('Сравнить требования · 1'));
  const pair = source.getByRole('region', { name: 'Сравнение R-02' });
  expect(pair).toHaveTextContent(firstText);
  expect(pair).toHaveTextContent(secondText);
  expect(within(pair).getByText('443', { selector: 'mark' })).toBeVisible();
  expect(within(pair).getByText('8443', { selector: 'mark' })).toBeVisible();
  expect(source.getByText(/В разных документах совпали коды/u)).toBeVisible();
  expect(
    source.getByRole('link', { name: 'Пересмотреть решение по новым требованиям' }),
  ).toHaveAttribute(
    'href',
    '/tasks/' + taskId + '/proposals?run=' + latest.id + '&cycle=2&resume=4',
  );
});

it('shows a real file update while keeping the pinned source and historical revision', async () => {
  const latest = analyzed(changedFile, secondText);
  server.use(
    http.get('/api/tasks/:task/overview', () => HttpResponse.json(overview(latest.id, latest.id))),
    http.get('/api/tasks/:task/documents/:file/versions', () =>
      HttpResponse.json([changedFile, storedFile]),
    ),
  );
  mount('/decisions/' + decisionId + '?version=1');
  expect(await screen.findByRole('link', { name: 'Открыть текущую редакцию №2' })).toHaveAttribute(
    'href',
    '/tasks/' + taskId + '/decisions',
  );
  const source = within(await screen.findByRole('region', { name: 'Актуальность оснований' }));
  expect(source.getByText('Нужна проверка')).toBeVisible();
  expect(source.getByText('Источники решения · BRD-04.md · v1')).toBeVisible();
  expect(source.getByText(/Есть более новая версия этого файла — BRD-04.md · v2/u)).toBeVisible();
  expect(source.getByRole('link', { name: 'Сравнить версии' })).toHaveAttribute(
    'href',
    '/tasks/' + taskId + '/documents?compare=' + storedFile.file_id,
  );
  expect(source.queryByText(/В этой модели приняты другие/u)).not.toBeInTheDocument();
});

it('explains a changed basis in the actual model without confusing it with a new upload', async () => {
  const applied = analyzed(changedFile, secondText);
  server.use(
    http.get('/api/tasks/:task/decision-memory/:decision', () => HttpResponse.json(savedChoice())),
    http.get('/api/tasks/:task/overview', () =>
      HttpResponse.json(overview(applied.id, applied.id)),
    ),
    http.get('/api/tasks/:task/extractions/:id', () => HttpResponse.json(applied)),
    http.get('/api/tasks/:task/documents/:file/versions', () =>
      HttpResponse.json([changedFile, storedFile]),
    ),
  );
  mount('/decisions/' + decisionId + '?version=2');
  const link = await screen.findByRole('link', { name: 'Требования модели · BRD-04.md · v2' });
  expect(link).toHaveAttribute('href', '/tasks/' + taskId + '/requirements?run=' + applied.id);
  expect(screen.getByText(/В этой модели приняты другие исходные версии/u)).toBeVisible();
  expect(screen.queryByText(/Модель опирается на другой анализ/u)).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Перейти к пересмотру решения' })).toHaveAttribute(
    'href',
    '/tasks/' + taskId + '/proposals',
  );
});

it('does not mark a byte-identical reupload as a change to the decision', async () => {
  server.use(
    http.get('/api/tasks/:task/documents/:file/versions', () =>
      HttpResponse.json([{ ...changedFile, sha256: storedFile.sha256 }, storedFile]),
    ),
  );
  mount('/decisions/' + decisionId + '?version=1');
  expect(await screen.findByText(/Содержимое совпадает/u)).toBeVisible();
  expect(screen.queryByText('Нужна проверка')).not.toBeInTheDocument();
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
