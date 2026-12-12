import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { setupServer } from 'msw/node';
import { ModelConnectionIndicator } from './model-connection';

const server = setupServer();
beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

it('shows the configured destination without provider calls and authorizes only the displayed profile', async () => {
  let checks = 0;
  let profile = 'first';
  server.use(
    http.get('/api/model/connection', () =>
      HttpResponse.json({
        config_digest: profile,
        model: 'local-model',
        endpoint: 'http://gpu-box:1234/v1',
        mode: 'local',
        structured_mode: 'native_json_schema',
        output_limit: profile === 'first' ? 512 : 1024,
      }),
    ),
    http.post('/api/model/check', async ({ request }) => {
      checks += 1;
      expect(await request.json()).toEqual({
        config_digest: profile,
        model: 'local-model',
        endpoint: 'http://gpu-box:1234/v1',
        authorized_requests: 2,
      });
      return HttpResponse.json({ chat_ok: true, structured_ok: true, requests: 2, error: null });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ModelConnectionIndicator />
    </QueryClientProvider>,
  );
  await userEvent.click(await screen.findByText('local-model · Локальная'));
  expect(screen.getByText(/http:\/\/gpu-box:1234\/v1/)).toBeVisible();
  expect(screen.getByText(/512 токенов/)).toBeVisible();
  expect(checks).toBe(0);
  await userEvent.click(
    screen.getByRole('button', { name: 'Разрешить до 2 запросов и проверить' }),
  );
  expect(await screen.findByRole('status')).toHaveTextContent('Чат: успешно. JSON: успешно.');
  profile = 'changed';
  await userEvent.click(screen.getByRole('button', { name: 'Обновить профиль' }));
  expect(await screen.findByText(/1024 токенов/)).toBeVisible();
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
  expect(checks).toBe(1);
  await userEvent.click(
    screen.getByRole('button', { name: 'Разрешить до 2 запросов и проверить' }),
  );
  expect(await screen.findByRole('status')).toHaveTextContent('Чат: успешно. JSON: успешно.');
  expect(checks).toBe(2);
});
