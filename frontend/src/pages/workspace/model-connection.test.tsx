import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { ModelSettings } from './model-connection';

function showSettings() {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ModelSettings canReturn={false} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return client;
}

const server = setupServer();
beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

it('shows the destination and checks the displayed profile on demand without budget approval', async () => {
  let checks = 0;
  let profile = 'first';
  server.use(
    http.get('/api/model/connection', () =>
      HttpResponse.json({
        config_digest: profile,
        model: 'local-model',
        endpoint: profile === 'first' ? 'http://gpu-box:1234/v1' : 'http://gpu-box:4321/v1',
        mode: 'local',
        structured_mode: 'native_json_schema',
      }),
    ),
    http.post('/api/model/check', async ({ request }) => {
      checks += 1;
      expect(await request.json()).toEqual({
        config_digest: profile,
        model: 'local-model',
        endpoint: profile === 'first' ? 'http://gpu-box:1234/v1' : 'http://gpu-box:4321/v1',
      });
      return HttpResponse.json({ chat_ok: true, structured_ok: true, error: null });
    }),
  );
  showSettings();
  expect(await screen.findByText('local-model')).toBeVisible();
  expect(screen.getByText('Локальная')).toBeVisible();
  expect(screen.getByText(/http:\/\/gpu-box:1234\/v1/)).toBeVisible();
  expect(checks).toBe(0);
  await userEvent.click(screen.getByRole('button', { name: 'Проверить подключение' }));
  expect(await screen.findByText('Чат: успешно')).toBeVisible();
  expect(screen.getByRole('status')).toHaveTextContent('Структурированный ответ: успешно');
  profile = 'changed';
  await userEvent.click(screen.getByRole('button', { name: 'Обновить профиль' }));
  expect(await screen.findByText(/http:\/\/gpu-box:4321\/v1/)).toBeVisible();
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
  expect(checks).toBe(1);
  await userEvent.click(screen.getByRole('button', { name: 'Проверить подключение' }));
  expect(await screen.findByText('Чат: успешно')).toBeVisible();
  expect(screen.getByRole('status')).toHaveTextContent('Структурированный ответ: успешно');
  expect(checks).toBe(2);
});

it('explains a provider outage after a successful chat probe', async () => {
  server.use(
    http.get('/api/model/connection', () =>
      HttpResponse.json({
        config_digest: 'external-profile',
        model: 'gemini-model',
        endpoint: 'https://provider.invalid/v1',
        mode: 'external',
        structured_mode: 'native_json_schema',
      }),
    ),
    http.post('/api/model/check', () =>
      HttpResponse.json({ chat_ok: true, structured_ok: false, error: 'unavailable' }),
    ),
  );
  showSettings();
  expect(await screen.findByText('gemini-model')).toBeVisible();
  expect(screen.getByText('Облачный API')).toBeVisible();
  expect(screen.queryByText(/bash start/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Проверить подключение' }));
  expect(await screen.findByRole('status')).toHaveTextContent('Провайдер недоступен');
});

const local = {
  config_digest: 'one',
  model: 'Модель 1',
  endpoint: 'http://localhost:3001/v1',
  mode: 'local',
  structured_mode: 'json_text',
};
it('allows recovery from an unavailable profile and distinguishes a skipped JSON probe', async () => {
  server.use(
    http.get('/api/model/connection', () => new HttpResponse(null, { status: 503 }), {
      once: true,
    }),
    http.get('/api/model/connection', () => HttpResponse.json(local)),
    http.post('/api/model/check', () =>
      HttpResponse.json({ chat_ok: false, structured_ok: false, error: 'connection' }),
    ),
  );
  showSettings();
  expect(await screen.findByRole('alert')).toHaveTextContent('Профиль недоступен');
  expect(screen.queryByRole('button', { name: 'Проверить подключение' })).toBeNull();
  await userEvent.click(screen.getByRole('button', { name: 'Обновить профиль' }));
  await userEvent.click(await screen.findByRole('button', { name: 'Проверить подключение' }));
  expect(await screen.findByRole('status')).toHaveTextContent('Нет соединения');
  expect(screen.getByText(/не проверялся из-за ошибки чата/)).toBeVisible();
});

it('ignores a late success for the previous profile while the next one is unverified', async () => {
  let release = () => {};
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  server.use(
    http.get('/api/model/connection', () => HttpResponse.json(local), { once: true }),
    http.get('/api/model/connection', () =>
      HttpResponse.json({ ...local, config_digest: 'two', model: 'Модель 2' }),
    ),
    http.post('/api/model/check', async () => {
      await pending;
      return HttpResponse.json({ chat_ok: true, structured_ok: true, error: null });
    }),
  );
  const client = showSettings();
  await userEvent.click(await screen.findByRole('button', { name: 'Проверить подключение' }));
  expect(screen.getByText('Идёт проверка')).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Обновить профиль' }));
  expect(await screen.findByText('Модель 2')).toBeVisible();
  release();
  await waitFor(() => expect(client.isMutating()).toBe(0));
  expect(screen.getByText('Не проверено')).toBeVisible();
  expect(screen.queryByText(/успешно/)).toBeNull();
});
