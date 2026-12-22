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

const server = setupServer(
  http.get('/api/model/providers', () => HttpResponse.json({ active_id: null, providers: [] })),
);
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

it('stores a new provider without selecting it or keeping the key in the form', async () => {
  const user = userEvent.setup();
  let saves = 0;
  const item = { name: 'My model', base_url: 'https://provider.example.org/v1', model: 'example' };
  server.use(
    http.get('/api/model/connection', () => HttpResponse.json(local)),
    http.post('/api/model/providers', async ({ request }) => {
      expect(await request.json()).toEqual({ ...item, api_key: 'sample-only' });
      saves++;
      return HttpResponse.json({
        active_id: null,
        providers: [{ ...item, id: '1a7d91c5-212a-49e7-af99-b29d453e9177' }],
      });
    }),
  );
  showSettings();
  await user.click(await screen.findByRole('button', { name: 'Добавить провайдера' }));
  await user.type(screen.getByLabelText('Название'), item.name);
  await user.type(screen.getByLabelText('Базовый URL'), item.base_url);
  await user.type(screen.getByLabelText('Модель'), item.model);
  const key = screen.getByLabelText('API-ключ');
  expect(key).toHaveAttribute('type', 'password');
  await user.type(key, 'sample-only');
  await user.click(screen.getByRole('button', { name: 'Сохранить провайдера' }));
  expect(await screen.findByText(item.name)).toBeVisible();
  expect(saves).toBe(1);
  expect(screen.queryByDisplayValue('sample-only')).toBeNull();
  await user.click(screen.getByRole('button', { name: 'Использовать' }));
  await user.click(screen.getByRole('button', { name: 'Отмена' }));
  expect(screen.getByText(local.model)).toBeVisible();
});
it('lets an architect choose a returned model and reset it on endpoint change', async () => {
  const user = userEvent.setup();
  server.use(
    http.get('/api/model/connection', () => HttpResponse.json(local)),
    http.post('/api/model/providers/models', async ({ request }) => {
      expect(await request.json()).toEqual({
        base_url: 'https://models.example.org/v1',
        api_key: 'synthetic',
      });
      return HttpResponse.json(['model-a', 'model-b']);
    }),
  );
  showSettings();
  await user.click(await screen.findByRole('button', { name: 'Добавить провайдера' }));
  const url = screen.getByLabelText('Базовый URL');
  await user.type(url, 'https://models.example.org/v1');
  await user.type(screen.getByLabelText('API-ключ'), 'synthetic');
  await user.click(screen.getByRole('button', { name: 'Загрузить модели' }));
  await user.selectOptions(await screen.findByRole('combobox', { name: 'Модель' }), 'model-b');
  expect(screen.getByLabelText('Модель')).toHaveValue('model-b');
  await user.clear(url);
  expect(screen.getByLabelText('Модель')).toHaveValue('');
  expect(screen.queryByRole('option', { name: 'model-b' })).toBeNull();
});
