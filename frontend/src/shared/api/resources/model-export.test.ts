import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { exportModelTable } from './model-export';

const server = setupServer();
const source = { kind: 'draft' as const, version: 4, digest: 'a'.repeat(64) };
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

it.each(['data', 'interactions'] as const)(
  'downloads the server %s table for the exact selected snapshot',
  async (artifact) => {
    server.use(
      http.post(`/api/tasks/task/model-${artifact}/export`, async ({ request }) => {
        expect(await request.json()).toEqual(source);
        return new HttpResponse('<html lang="ru"><body>Сохранённая редакция 4</body></html>', {
          headers: {
            'Content-Type': artifact === 'data' ? 'text/html; charset=utf-8' : 'Text/HTML',
          },
        });
      }),
    );
    const result = await exportModelTable('task', source, artifact);
    expect(await result.text()).toBe('<html lang="ru"><body>Сохранённая редакция 4</body></html>');
  },
);

it('does not turn a missing historical snapshot into a downloaded error file', async () => {
  server.use(
    http.post('/api/tasks/task/model-interactions/export', () =>
      HttpResponse.json({ code: 'not_found' }, { status: 404 }),
    ),
  );
  await expect(exportModelTable('task', source, 'interactions')).rejects.toMatchObject({
    status: 404,
    code: 'not_found',
  });
});

it('rejects a non-HTML response instead of naming it an architecture table', async () => {
  server.use(
    http.post('/api/tasks/task/model-interactions/export', () =>
      HttpResponse.json({ status: 'pending' }),
    ),
  );
  await expect(exportModelTable('task', source, 'interactions')).rejects.toThrow(
    'неизвестный формат',
  );
});

it('rejects a lookalike media type even when the export request succeeds', async () => {
  server.use(
    http.post(
      '/api/tasks/task/model-data/export',
      () => new HttpResponse('not a table', { headers: { 'Content-Type': 'text/html-template' } }),
    ),
  );
  await expect(exportModelTable('task', source, 'data')).rejects.toThrow('неизвестный формат');
});

it('rejects an export with no declared media type as an unknown format', async () => {
  server.use(http.post('/api/tasks/task/model-data/export', () => new HttpResponse(null)));
  await expect(exportModelTable('task', source, 'data')).rejects.toThrow('неизвестный формат');
});

it('preserves the HTTP status when a gateway returns a non-JSON error', async () => {
  server.use(
    http.post(
      '/api/tasks/task/model-data/export',
      () => new HttpResponse('offline', { status: 502 }),
    ),
  );
  const download = exportModelTable('task', source, 'data');
  await expect(download).rejects.toMatchObject({ status: 502, code: null });
  await expect(download).rejects.toThrow(/\S/);
});
