import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import type { DocumentVersion, ParsedDocument } from '../../../shared/api/resources/documents';
import { fixtureHash, fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { VersionViewer } from './version-viewer';

const separator = '| --- | --- |';
const versionId = fixtureId('version');
const parsed: ParsedDocument = {
  file_id: fixtureId('file'),
  version_id: versionId,
  sha256: fixtureHash('source'),
  parser_version: 'documents-v1',
  text: `| ID | Rule |\n${separator}\n| Kafka | Keep 30 days |`,
  fragments: [
    {
      fragment_id: fixtureId('header'),
      text: '| ID | Rule |',
      locator: { kind: 'lines', start: 48, end: 48, section: '', path: '' },
    },
    {
      fragment_id: fixtureId('delimiter'),
      text: separator,
      locator: { kind: 'lines', start: 49, end: 49, section: '', path: '' },
    },
    {
      fragment_id: fixtureId('kafka'),
      text: '| Kafka | Keep 30 days |',
      locator: { kind: 'lines', start: 50, end: 50, section: '', path: '' },
    },
  ],
  warnings: [],
  structure: {
    tables: [{ header_line: 48, delimiter_line: 49, end_line: 50, header_text: '| ID | Rule |' }],
  },
};
const version: DocumentVersion = {
  file_id: fixtureId('file'),
  task_id: fixtureId('task'),
  version_id: versionId,
  sha256: fixtureHash('source'),
  mime_type: 'text/markdown',
  size: 1,
  original_name: 'rules.md',
  uploaded_at: '2026-11-28T12:00:00Z',
  storage_key: `${fixtureId('task')}/${versionId}`,
};
const server = setupServer(
  http.get('/api/documents/:id/versions', () => HttpResponse.json([version])),
  http.get('/api/document-versions/:id/addendum-sources', () => HttpResponse.json([])),
  http.get('/api/document-versions/:id/addendums', () => HttpResponse.json([])),
  http.get('/api/document-versions/:id', () => HttpResponse.json(version)),
  http.get('/api/document-versions/:id/parsed', () => HttpResponse.json(parsed)),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => server.resetHandlers());

function show(fragmentId: string | null = null, address = '/') {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={[address]}>
        <VersionViewer versionId={versionId} fragmentId={fragmentId} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

it('keeps the return link focused when parsed source arrives after a keyboard action', async () => {
  let release: () => void = () => {
    throw new Error('Response gate has not been initialized');
  };
  const response = new Promise<void>((resolve) => {
    release = resolve;
  });
  server.use(
    http.get('/api/document-versions/:id/parsed', async () => {
      await response;
      return HttpResponse.json(parsed);
    }),
  );
  show(fixtureId('kafka'), '/documents?returnTo=%2Frequirements');
  const back = await screen.findByRole('link', { name: 'Вернуться к требованию' });
  back.focus();
  expect(back).toHaveFocus();

  release();

  expect(await screen.findByRole('article', { name: 'Строка 50' })).toBeVisible();
  expect(back).toHaveFocus();
});

it('shows a plain source fragment once without an identical original', async () => {
  const text = 'Утверждённый пример для одного музея.';
  const id = fixtureId('plain');
  server.use(
    http.get('/api/document-versions/:id/parsed', () =>
      HttpResponse.json({
        ...parsed,
        text,
        fragments: [
          {
            fragment_id: id,
            text,
            locator: { kind: 'lines', start: 2, end: 2, section: '', path: '' },
          },
        ],
        structure: null,
      }),
    ),
  );
  show(id);
  const selected = await screen.findByRole('article', { name: 'Строка 2' });
  expect(within(selected).getByText(text)).toBeVisible();
  expect(within(selected).queryByText('Оригинал фрагмента')).not.toBeInTheDocument();
});

it('shows Kafka with its physical line while omitting the technical separator card', async () => {
  show();
  expect(await screen.findByRole('cell', { name: 'Kafka' })).toBeVisible();
  expect(screen.getByRole('cell', { name: 'Keep 30 days' })).toBeVisible();
  expect(screen.queryByText(separator)).not.toBeInTheDocument();
  expect(screen.queryByRole('article', { name: 'Строка 50' })).not.toBeInTheDocument();
});

it('resolves a saved separator fragment link without offering a discussion card', async () => {
  show(fixtureId('delimiter'));
  const selected = await screen.findByRole('article', { name: 'Строка 49' });
  expect(screen.queryByText(separator)).not.toBeInTheDocument();
  await userEvent.click(within(selected).getByText('Оригинал фрагмента'));
  expect(screen.getByText(separator)).toBeVisible();
  expect(within(selected).queryByRole('button', { name: 'Обсудить' })).not.toBeInTheDocument();
  expect(screen.queryByText(/Указанный фрагмент отсутствует/)).not.toBeInTheDocument();
});

it('renders the saved table structure with an addressable original row', async () => {
  show();
  const table = await screen.findByRole('table', { name: 'Табличный фрагмент · 48–50' });
  expect(
    within(table)
      .getAllByRole('columnheader')
      .map((heading) => heading.textContent),
  ).toEqual(['ID', 'Rule', 'Источник']);
  expect(within(table).getByRole('cell', { name: 'Kafka' })).toBeVisible();
  expect(within(table).getByRole('cell', { name: 'Keep 30 days' })).toBeVisible();
  expect(within(table).getByRole('link', { name: 'Строка 50' })).toHaveAttribute(
    'href',
    `/documents?version=${versionId}&fragment=${fixtureId('kafka')}`,
  );
});

it('names the saved revision and reveals its exact identity only on request', async () => {
  show();
  expect(await screen.findByRole('heading', { name: 'rules.md · v1' })).toBeVisible();
  expect(screen.getByText(/SHA-256:/)).not.toBeVisible();
  await userEvent.click(screen.getByText('Технические сведения об источнике'));
  expect(screen.getByText(/SHA-256:/)).toHaveTextContent(version.sha256);
  expect(screen.getByText(/SHA-256:/)).toHaveTextContent(versionId);
  expect(screen.getByRole('link', { name: 'Скачать оригинал' })).toHaveAttribute(
    'href',
    `/api/document-versions/${versionId}/content`,
  );
});

it('distinguishes saved PDF lines on the same page and keeps their exact parser identity in disclosure', async () => {
  const selectedId = fixtureId('pdf-r03-line');
  const nextId = fixtureId('pdf-r03-continuation');
  server.use(
    http.get('/api/document-versions/:id/parsed', () =>
      HttpResponse.json({
        ...parsed,
        structure: null,
        fragments: [
          {
            fragment_id: selectedId,
            text: 'R-03   Хранить продажи за последние 30 календарных дней, включая текущий',
            locator: { kind: 'page', start: 1, end: 1, section: '', path: 'page/1/line/34' },
          },
          {
            fragment_id: nextId,
            text: 'день, по UTC. С начала нового дня продажи вне окна не попадают в отчёты;',
            locator: { kind: 'page', start: 1, end: 1, section: '', path: 'page/1/line/35' },
          },
        ],
      }),
    ),
  );
  show(selectedId);
  const selected = await screen.findByRole('article', { name: 'Страница 1 · строка 34' });
  expect(within(selected).getByText('Страница 1 · строка 34', { exact: true })).toBeVisible();
  expect(selected).toHaveFocus();
  expect(within(selected).getByText('page/1/line/34', { exact: true })).not.toBeVisible();
  expect(within(selected).getByText(selectedId, { exact: true })).not.toBeVisible();
  await userEvent.click(within(selected).getByText('Технические сведения фрагмента'));
  expect(within(selected).getByText('page/1/line/34', { exact: true })).toBeVisible();
  expect(within(selected).getByText(selectedId, { exact: true })).toBeVisible();
  await userEvent.click(screen.getByText('Документ целиком'));
  expect(screen.getByRole('link', { name: 'Страница 1 · строка 35' })).toHaveAttribute(
    'href',
    `/documents?version=${versionId}&fragment=${nextId}`,
  );
});
