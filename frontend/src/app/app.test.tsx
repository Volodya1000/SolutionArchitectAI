import { defaultTaskHandlers } from '../shared/api/resources/task-test-fixtures';
import {
  emptyChecks,
  emptyOverview,
  fixtureId,
} from '../shared/api/resources/test-network-fixtures';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import { App } from './app';

vi.mock('../features/overview', () => ({ TaskOverview: () => <h1>Обзор проектирования</h1> }));

const original = {
  id: fixtureId('saved-chat'),
  task_id: fixtureId('task'),
  title: 'Сохранённый диалог',
  created_at: '2026-11-26T00:00:00Z',
};
const created = { ...original, id: fixtureId('new-chat'), title: 'Новый чат' };
const server = setupServer(
  http.get('/api/tasks/:task/architecture-checks/runs', () => HttpResponse.json(emptyChecks)),
  ...defaultTaskHandlers(),
  http.get('/api/tasks/:task/overview', ({ params }) =>
    HttpResponse.json(emptyOverview(String(params.task), 'Задача')),
  ),
  http.get('/api/tasks/:task/architecture-draft', () => new HttpResponse(null, { status: 404 })),
  http.get('/api/tasks/:task/diagram-sources', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/chats/:chat/diagrams', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/chats/:chat/proposals', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/chats/:chat/sketches', () => HttpResponse.json([])),
  http.get('/api/preferences', () => HttpResponse.json({ theme: 'system' })),
  http.get('/api/model/connection', () =>
    HttpResponse.json({
      model: 'fake-chat',
      endpoint: 'http://fake-llm:8000',
      config_digest: 'test-profile',
      mode: 'fake',
      structured_mode: 'native_json_schema',
    }),
  ),
  http.get('/api/chats/:id/discussion', () => HttpResponse.json(null)),
);

beforeAll(async () => {
  server.listen({ onUnhandledFrame: 'error' });
  // Keep Vite's first transform of the chat bundle outside the navigation test.
  await import('../features/chat');
});
afterEach(() => {
  server.resetHandlers();
  window.history.replaceState(null, '', '/');
});
afterAll(() => server.close());

it('opens a saved chat by URL and navigates to a newly created conversation', async () => {
  const chats = [original];
  let submitted: unknown;
  let completeCreation = () => {};
  const creation = new Promise<void>((resolve) => {
    completeCreation = resolve;
  });
  server.use(
    http.get('/api/chats', () => HttpResponse.json(chats)),
    http.get('/api/chats/:chatId', ({ params }) => {
      const chat = chats.find(({ id }) => id === params.chatId);
      if (!chat) return new HttpResponse(null, { status: 404 });
      return HttpResponse.json({
        chat,
        runs: [],
        messages:
          chat.id === original.id
            ? [
                {
                  id: fixtureId('saved-message'),
                  role: 'user',
                  content: 'Согласуем границы сервиса',
                  position: 1,
                  incomplete: false,
                },
              ]
            : [],
      });
    }),
    http.post('/api/chats', async ({ request }) => {
      submitted = await request.json();
      await creation;
      chats.push(created);
      return HttpResponse.json(created, { status: 201 });
    }),
  );
  window.history.replaceState(null, '', `/chats/${fixtureId('saved-chat')}`);

  render(<App />);

  expect(await screen.findByText('Согласуем границы сервиса', {}, { timeout: 5000 })).toBeVisible();
  expect(screen.getByRole('heading', { name: original.title })).toBeVisible();
  expect(screen.queryByRole('navigation', { name: 'Чаты' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('link', { name: /SolutionArchitect/ }));
  expect(
    await screen.findByRole('heading', { name: 'Обзор проектирования', level: 1 }),
  ).toBeVisible();
  await userEvent.click(screen.getByRole('link', { name: 'Обсуждения' }));
  expect(await screen.findByRole('link', { name: original.title })).toBeVisible();

  const start = screen.getByRole('button', { name: 'Новый чат' });
  await userEvent.click(start);
  await waitFor(() => expect(start).toBeDisabled());
  expect(screen.getByRole('button', { name: 'Новый чат' })).toBeDisabled();
  completeCreation();

  expect(await screen.findByRole('heading', { name: created.title })).toBeVisible();
  expect(submitted).toEqual({});
  expect(screen.queryByRole('navigation', { name: 'Чаты' })).not.toBeInTheDocument();
  expect(window.location.pathname).toBe(`/chats/${fixtureId('new-chat')}`);
  expect(await screen.findByRole('textbox', { name: 'Сообщение' })).toBeVisible();
  expect(screen.queryByText('Согласуем границы сервиса')).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole('link', { name: 'Все обсуждения' }));
  expect(await screen.findByRole('link', { name: created.title })).toBeVisible();
  await userEvent.click(screen.getByRole('link', { name: original.title }));
  expect(await screen.findByText('Согласуем границы сервиса')).toBeVisible();
  expect(window.location.pathname).toBe(`/chats/${fixtureId('saved-chat')}`);
});
