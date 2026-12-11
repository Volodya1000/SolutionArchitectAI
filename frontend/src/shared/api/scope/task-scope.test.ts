import { http, HttpResponse } from 'msw';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { setupServer } from 'msw/node';
import { z } from 'zod';
const server = setupServer();
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => server.resetHandlers());
import { taskClient } from './task-scope';

it('keeps requests, subscriptions and cache entries in the captured task', async () => {
  server.use(
    http.get('/api/tasks/:task/documents', ({ params }) =>
      HttpResponse.json({ task: params.task }),
    ),
  );
  const a = taskClient('task-a');
  const b = taskClient('task-b');
  const schema = z.object({ task: z.string() });
  expect(await a.resource('/documents', schema)).toEqual({ task: 'task-a' });
  expect(await b.resource('/documents', schema)).toEqual({ task: 'task-b' });
  expect(a.key).not.toEqual(b.key);
  expect(a.url('/runs/run-a/events')).toBe('/api/tasks/task-a/runs/run-a/events');
  expect(b.url('/document-versions/source-a/content')).toBe(
    '/api/tasks/task-b/document-versions/source-a/content',
  );
});
