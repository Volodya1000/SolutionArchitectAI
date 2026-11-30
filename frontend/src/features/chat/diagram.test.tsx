import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { DiagramPicker } from './diagram-picker';

const source = { kind: 'draft', version: 1, digest: 'a'.repeat(64) };
const server = setupServer(
  http.get('/api/tasks/:task/diagram-sources', () =>
    HttpResponse.json([{ source, label: 'Черновик №1 · сегодня' }]),
  ),
  http.post('/api/tasks/:task/diagram-views', () =>
    HttpResponse.json({
      views: [{ id: '50000000-0000-4000-8000-000000000006', name: 'Потоки данных отчётности' }],
    }),
  ),
  http.post('/api/tasks/:task/chats/:chat/diagrams', () =>
    HttpResponse.json(
      { code: 'diagram_renderer_unavailable', message: 'PlantUML недоступен' },
      { status: 503 },
    ),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

it('selects named revisions and views without a run, and explains renderer failure', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <DiagramPicker taskId="task" chatId="chat" />
    </QueryClientProvider>,
  );
  await userEvent.click(screen.getByRole('button', { name: 'Показать схему модели' }));
  expect(await screen.findByRole('option', { name: 'Черновик №1 · сегодня' })).toBeVisible();
  const view = await screen.findByRole('combobox', { name: 'Представление' });
  expect(
    await within(view).findByRole('option', { name: 'Потоки данных отчётности' }),
  ).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Добавить схему в чат' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('PlantUML');
});
