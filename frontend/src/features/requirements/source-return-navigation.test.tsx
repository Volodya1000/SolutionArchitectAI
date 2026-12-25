import { http, HttpResponse } from 'msw';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, it, expect, vi } from 'vitest';
import { MemoryRouter, Routes, Route } from 'react-router';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { setupServer } from 'msw/node';
import { Requirements } from './requirements';
import { SourceReturnLink } from '../../shared/ui/navigation/source-return';
import { mockExtractions } from '../../shared/api/resources/extraction-test-fixtures';
import {
  fixtureHash,
  fixtureId,
  storedModelProfileFixture,
} from '../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../shared/storage/session-storage';
const run = {
  pipeline_versions: null,
  current_pipeline_versions: null,
  version_ids: [],
  model_profile: storedModelProfileFixture,
  contract_version: 'requirements-1',
  prompt_version: 'extract-6',
  id: fixtureId('old-run'),
  status: 'completed',
  progress: { completed_parts: 1, total_parts: 1 },
  error_code: null,
  created_at: '2026-12-12T12:00:00Z',
  model: 'fake',
  coverage: { warnings: [], complete: true, total_fragments: 1, processed_fragments: 1 },
  requirements: [
    {
      id: fixtureId('old-requirement'),
      category: 'functional',
      original_text: 'Старое требование',
      normalized_text: 'Исходный выбранный анализ',
      sources: [
        {
          file_id: fixtureId('file'),
          version_id: fixtureId('version'),
          sha256: fixtureHash('hash'),
          fragment_id: fixtureId('fragment'),
          locator: { kind: 'lines', start: 1, end: 1, section: '' },
          quote: 'Старое требование',
          status: 'verified',
          reason: null,
        },
      ],
      status: 'needs_review',
    },
  ],
};
const latest = {
  ...run,
  id: fixtureId('new-run'),
  created_at: '2026-12-12T12:10:00Z',
  requirements: [
    {
      ...run.requirements[0],
      id: fixtureId('new-requirement'),
      normalized_text: 'Другой новый анализ',
    },
  ],
};
const server = setupServer(
  ...mockExtractions([run]),
  http.get(
    '/api/document-versions/' + fixtureId('version'),
    () => new HttpResponse(null, { status: 404 }),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
  vi.restoreAllMocks();
});
it('shows the exact quote alongside a distinct formulation without leaving or scrolling the register', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/requirements']}>
        <Requirements />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const row = await screen.findByRole('row', { name: /Исходный выбранный анализ/ });
  const link = within(row).getByRole('link', { name: 'Открыть цитату' });
  const register = screen.getByLabelText('Таблица требований');
  register.scrollTop = 160;
  await userEvent.click(link);
  const dialog = screen.getByRole('dialog', { name: 'Цитата из документа' });
  expect(within(dialog).getByText('Старое требование')).toBeVisible();
  expect(within(dialog).getByText('Исходный выбранный анализ')).toBeVisible();
  expect(within(dialog).getByText('Строка 1')).not.toBeVisible();
  await userEvent.click(within(dialog).getByText('Технические сведения источника'));
  expect(within(dialog).getByText('Строка 1')).toBeVisible();
  expect(
    within(dialog).getByText(`Версия ${fixtureId('version')} · Фрагмент ${fixtureId('fragment')}`),
  ).toBeVisible();
  expect(within(dialog).getByRole('link', { name: 'Открыть в документе' })).toHaveAttribute(
    'href',
    link.getAttribute('href'),
  );
  await userEvent.click(within(dialog).getByRole('button', { name: 'Закрыть просмотр' }));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(link).toHaveFocus();
  expect(register.scrollTop).toBe(160);
});
it('restores saved register positions without a second centering of the selected row', async () => {
  const center = vi.spyOn(HTMLElement.prototype, 'scrollIntoView');
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/requirements']}>
        <Routes>
          <Route path="/requirements" element={<Requirements />} />
          <Route path="/documents" element={<SourceReturnLink />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const row = await screen.findByRole('row', { name: /Исходный выбранный анализ/ });
  const register = screen.getByLabelText('Таблица требований');
  const content = screen.getByRole('region', { name: 'Рабочая область требований' });
  register.scrollTop = 250;
  register.scrollLeft = 20;
  content.scrollTop = 50;
  await userEvent.click(within(row).getByRole('link', { name: 'Открыть цитату' }));
  await userEvent.click(screen.getByRole('link', { name: 'Открыть в документе' }));
  center.mockClear();
  await userEvent.click(screen.getByRole('link', { name: 'Вернуться к требованию' }));
  const returned = await screen.findByRole('row', { name: /Исходный выбранный анализ/ });
  const restored = screen.getByLabelText('Таблица требований');
  expect(restored.scrollTop).toBe(250);
  expect(restored.scrollLeft).toBe(20);
  expect(screen.getByRole('region', { name: 'Рабочая область требований' }).scrollTop).toBe(50);
  expect(returned).toHaveFocus();
  expect(center).not.toHaveBeenCalled();
});
it('returns to the originating analysis when history changes while the source is open', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/requirements']}>
        <Routes>
          <Route path="/requirements" element={<Requirements />} />
          <Route path="/documents" element={<SourceReturnLink />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByText('Исходный выбранный анализ');
  await userEvent.click(screen.getByRole('link', { name: 'Открыть цитату' }));
  await userEvent.click(screen.getByRole('link', { name: 'Открыть в документе' }));
  expect(screen.getByText(/Проверяем требование: Исходный выбранный анализ/)).toBeVisible();
  server.use(...mockExtractions([latest, run]));
  client.clear();
  await userEvent.click(screen.getByRole('link', { name: 'Вернуться к требованию' }));
  expect(await screen.findByText('Исходный выбранный анализ')).toBeVisible();
  expect(screen.queryByText('Другой новый анализ')).not.toBeInTheDocument();
});
it('returns to the row whose source was opened even when the register had another selected row', async () => {
  const second = {
    ...run.requirements[0],
    id: fixtureId('second-requirement'),
    normalized_text: 'Вторая выбранная строка',
  };
  server.use(...mockExtractions([{ ...run, requirements: [...run.requirements, second] }]));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter
        initialEntries={[`/requirements?run=${run.id}&requirement=${run.requirements[0]!.id}`]}
      >
        <Routes>
          <Route path="/requirements" element={<Requirements />} />
          <Route path="/documents" element={<SourceReturnLink />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const row = await screen.findByRole('row', { name: /Вторая выбранная строка/ });
  const source = within(row).getByRole('link', { name: 'Открыть цитату' });
  await userEvent.click(source);
  await userEvent.click(screen.getByRole('link', { name: 'Открыть в документе' }));
  await userEvent.click(screen.getByRole('link', { name: 'Вернуться к требованию' }));
  const returned = await screen.findByRole('row', { name: /Вторая выбранная строка/ });
  expect(returned).toHaveAttribute('aria-selected', 'true');
});
