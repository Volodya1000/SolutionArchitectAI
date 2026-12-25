import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { fixtureHash, fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { scopeKey } from '../../shared/api/scope/task-address';
import { sessionStore } from '../../shared/storage/session-storage';
import { Documents } from './documents';
import { analysisDraft, extractionCommand } from './saved-work';

const v1 = {
  file_id: fixtureId('file'),
  version_id: fixtureId('v1'),
  task_id: fixtureId('task'),
  uploaded_at: '2026-11-27T12:00:00Z',
  mime_type: 'text/markdown',
  original_name: 'BRD.md',
  storage_key: 'fixture-key',
  size: 3,
  sha256: fixtureHash('abc'),
};
const v2 = { ...v1, version_id: fixtureId('v2'), original_name: 'BRD-2.md' };
const server = setupServer(
  http.get('/api/extractions/history', () => HttpResponse.json({ items: [], has_more: false })),
  http.get('/api/extraction-operations/:id', () => new HttpResponse(null, { status: 404 })),
  http.get('/api/document-versions/:id/parsed', ({ params }) =>
    HttpResponse.json({
      ...(params.id === v1.version_id ? v1 : v2),
      parser_version: '1',
      fragments: [],
      text: params.id === v1.version_id ? '30 дней' : '45 дней',
    }),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});

function documentState(archived: string[], whole: boolean) {
  const unavailable = whole ? [v1.version_id, v2.version_id] : archived;
  return {
    name: 'BRD.md',
    file_id: v1.file_id,
    task_id: v1.task_id,
    created_at: v1.uploaded_at,
    archived_at: whole ? v1.uploaded_at : null,
    archived_version_ids: unavailable,
    latest_version: [v2, v1].find((version) => !unavailable.includes(version.version_id)) ?? null,
  };
}

function show({
  archived = [],
  whole = false,
  search = '',
  cached = false,
  loseReply = false,
}: {
  archived?: string[];
  whole?: boolean;
  search?: string;
  cached?: boolean;
  loseReply?: boolean;
} = {}) {
  const writes: unknown[] = [];
  const histories: string[] = [];
  const matches: string[] = [];
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 1000 } },
  });
  if (cached) client.setQueryData(taskKeys(scopeKey).documents(), [documentState([], false)]);
  server.use(
    http.get('/api/documents', () => HttpResponse.json([documentState(archived, whole)])),
    http.get('/api/documents/:id/versions', ({ params }) => {
      histories.push(String(params.id));
      return HttpResponse.json([v2, v1]);
    }),
    http.get('/api/extractions/matching', ({ request }) => {
      matches.push(request.url);
      return HttpResponse.json({ active: null, current_completed: null, latest_completed: null });
    }),
    http.put('/api/documents/:id/archive', async ({ params, request }) => {
      writes.push([params.id, await request.json()]);
      whole = !whole;
      return loseReply ? HttpResponse.error() : HttpResponse.json({ archived: whole });
    }),
    http.put('/api/documents/:id/versions/:version/archive', async ({ params, request }) => {
      const id = String(params.version);
      writes.push([params.id, id, await request.json()]);
      const add = !archived.includes(id);
      archived = add ? [...archived, id] : archived.filter((old) => old !== id);
      return HttpResponse.json({ archived: add });
    }),
  );
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/documents' + search]}>
        <Documents />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { writes, histories, matches };
}

const click = async (name: string | RegExp) =>
  userEvent.click(await screen.findByRole('button', { name }));

async function confirm(name = 'В архив') {
  const dialog = await screen.findByRole('dialog');
  await userEvent.click(within(dialog).getByRole('button', { name }));
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
}

it('confirms only the addressed version and preserves source links, pending command and analysis instructions', async () => {
  const command = {
    operation_id: fixtureId('operation'),
    version_ids: [v2.version_id],
    analysis_scope: 'Ранее запущенный анализ',
  };
  extractionCommand.save(command);
  analysisDraft.save({ versionIds: [v1.version_id, v2.version_id], scope: 'Только отчёты' });
  const { writes, histories } = show();
  await screen.findByText('Выбрано версий: 2.');
  expect(histories).toEqual([]);
  await click('История версий BRD.md');
  await click('Архивировать BRD-2.md · v2');
  const dialog = screen.getByRole('dialog', { name: 'Архивировать версию?' });
  expect(dialog).toHaveTextContent('BRD-2.md · v2');
  expect(dialog).toHaveTextContent('BRD.md');
  expect(dialog).toHaveTextContent(/цитаты/iu);
  await click('Отмена');
  expect(writes).toEqual([]);
  await click('Архивировать BRD-2.md · v2');
  await confirm();
  expect(writes).toEqual([[v1.file_id, v2.version_id, { archived: true }]]);
  expect(screen.getByLabelText('Анализировать BRD.md · v1')).toBeChecked();
  expect(screen.getByLabelText('Анализировать BRD-2.md · v2')).toBeDisabled();
  expect(screen.getByRole('link', { name: 'BRD-2.md · v2' })).toHaveAttribute(
    'href',
    '/documents?version=' + v2.version_id,
  );
  expect(analysisDraft.read()).toEqual({ versionIds: [v1.version_id], scope: 'Только отчёты' });
  expect(extractionCommand.read()).toEqual(command);
  await click('Восстановить BRD-2.md · v2');
  await confirm('Восстановить');
  expect(writes[1]).toEqual([v1.file_id, v2.version_id, { archived: false }]);
  expect(screen.getByLabelText('Анализировать BRD-2.md · v2')).toBeEnabled();
  expect(screen.getByLabelText('Анализировать BRD-2.md · v2')).not.toBeChecked();
  expect(extractionCommand.read()).toEqual(command);
  // Neither operation changed the immutable full history or its numbering.
  expect(histories).toEqual([v1.file_id]);
});

it('prunes stale archived choices before matching, keeping diff available without selecting an archived version', async () => {
  analysisDraft.save({ versionIds: [v2.version_id, v1.version_id], scope: 'Проверить сроки' });
  const { matches } = show({ archived: [v2.version_id] });
  expect(await screen.findByRole('checkbox', { name: /Выбрать последнюю версию/ })).toBeChecked();
  await waitFor(() => expect(matches.length).toBeGreaterThan(0));
  expect(matches.join()).not.toContain(v2.version_id);
  expect(analysisDraft.read()).toEqual({ versionIds: [v1.version_id], scope: 'Проверить сроки' });
  await click('История версий BRD.md');
  await click('Сравнить версии');
  const dialog = screen.getByRole('dialog');
  expect(await within(dialog).findByText('45', { selector: 'ins' })).toBeVisible();
  expect(within(dialog).getByRole('button', { name: 'Выбрать v2 для анализа' })).toBeDisabled();
  expect(within(dialog).getByRole('combobox', { name: 'Стало' })).toHaveDisplayValue(/v2.*архив/iu);
});

it('archives the whole document separately and preserves earlier version archives on restore', async () => {
  const { writes } = show({ archived: [v1.version_id] });
  await userEvent.click(await screen.findByRole('checkbox', { name: /Выбрать последнюю версию/ }));
  await click('Добавить версию BRD.md');
  expect(screen.getByRole('combobox', { name: 'Куда загрузить файл' })).toHaveFocus();
  expect(screen.getByLabelText('Новая редакция BRD.md')).toBeVisible();
  await click('Архивировать документ BRD.md');
  const dialog = screen.getByRole('dialog', { name: 'Архивировать документ целиком?' });
  expect(dialog).toHaveTextContent('BRD.md');
  expect(dialog).toHaveTextContent(/все версии/iu);
  await confirm();
  expect(writes).toEqual([[v1.file_id, { archived: true }]]);
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  expect(screen.queryByRole('option', { name: /BRD.md/ })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Быстрый эскиз по BRD' })).not.toBeInTheDocument();
  expect(analysisDraft.read().versionIds).toEqual([]);
  await click(/Архив документов/);
  await click('История версий BRD.md');
  expect(await screen.findByRole('link', { name: 'BRD.md · v1' })).toBeVisible();
  expect(screen.getByLabelText('Анализировать BRD-2.md · v2')).toBeDisabled();
  expect(
    screen.queryByRole('button', { name: 'Восстановить BRD.md · v1' }),
  ).not.toBeInTheDocument();
  await click('Восстановить документ BRD.md');
  await confirm('Восстановить');
  expect(writes[1]).toEqual([v1.file_id, { archived: false }]);
  expect(screen.getByLabelText('Новый документ')).toBeVisible();
  expect(screen.getByRole('checkbox', { name: /Выбрать последнюю версию/ })).not.toBeChecked();
  await click('История версий BRD.md');
  expect(await screen.findByLabelText('Анализировать BRD.md · v1')).toBeDisabled();
  expect(screen.getByLabelText('Анализировать BRD-2.md · v2')).toBeEnabled();
});

it('explains an empty active card and keeps its version restoration available on a failed request', async () => {
  show({ archived: [v1.version_id, v2.version_id] });
  expect(await screen.findByText(/Все версии в архиве/u)).toBeVisible();
  expect(screen.getByRole('button', { name: 'Добавить версию BRD.md' })).toBeEnabled();
  await click('История версий BRD.md');
  server.use(
    http.put(
      '/api/documents/:id/versions/:version/archive',
      () => new HttpResponse(null, { status: 503 }),
      { once: true },
    ),
  );
  await click('Восстановить BRD.md · v1');
  const dialog = screen.getByRole('dialog');
  await userEvent.click(within(dialog).getByRole('button', { name: 'Восстановить' }));
  expect(await within(dialog).findByRole('alert')).toBeVisible();
  expect(screen.getByLabelText('Анализировать BRD.md · v1')).toBeDisabled();
  await confirm('Восстановить');
  expect(screen.getByLabelText('Анализировать BRD.md · v1')).toBeEnabled();
});

it('opens a bookmarked comparison even if its document is now archived', async () => {
  show({ whole: true, search: '?compare=' + v1.file_id });
  const comparison = await screen.findByRole('dialog', { name: 'Сравнение версий BRD' });
  expect(within(comparison).getByRole('button', { name: 'Выбрать v2 для анализа' })).toBeDisabled();
  expect(screen.queryByLabelText('Новая редакция BRD.md')).not.toBeInTheDocument();
});

it('refreshes a recently cached card before matching a draft archived by another session', async () => {
  analysisDraft.save({ versionIds: [v2.version_id], scope: 'Сроки' });
  const { matches } = show({ cached: true, archived: [v2.version_id] });
  await waitFor(() => expect(analysisDraft.read()).toEqual({ versionIds: [], scope: 'Сроки' }));
  expect(matches).toEqual([]);
  expect(screen.getByRole('button', { name: 'Извлечь требования' })).toBeDisabled();
});

it('recognizes an already archived document after a lost response without another write', async () => {
  const { writes } = show({ loseReply: true });
  await click('Архивировать документ BRD.md');
  await confirm();
  expect(await screen.findByRole('button', { name: /Архив документов/ })).toHaveFocus();
  expect(writes).toEqual([[v1.file_id, { archived: true }]]);
});
