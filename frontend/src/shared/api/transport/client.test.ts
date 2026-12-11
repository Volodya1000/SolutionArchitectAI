import { afterEach, expect, it, vi } from 'vitest';
import { z } from 'zod';
import { ApiError } from '../errors/api-error';
import { request, sendRequest } from './client';
import { resourceRequest } from './resource-client';
import { InputValidationError, MESSAGE_LIMIT_HINT } from '../errors/validation';

afterEach(() => vi.unstubAllGlobals());

it('preserves cancellation so callers can distinguish it from a network failure', async () => {
  const controller = new AbortController();
  const cancellation = new DOMException('Cancelled', 'AbortError');
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(cancellation));
  controller.abort();

  await expect(sendRequest('/model', { signal: controller.signal })).rejects.toBe(cancellation);
});

it('retains resource error codes and domain messages', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(Response.json({ code: 'stale_revision' }, { status: 409 })),
  );
  await expect(resourceRequest('/resource', z.string())).rejects.toMatchObject({
    status: 409,
    code: 'stale_revision',
    message: 'Ревизия изменилась. Черновик сохранён; проверьте актуальное состояние.',
  });
});

it('keeps the chat length hint separate from resource validation failures', async () => {
  const body = { detail: [{ loc: ['body', 'content'], type: 'string_too_long' }] };
  vi.stubGlobal(
    'fetch',
    vi.fn().mockImplementation(() => Promise.resolve(Response.json(body, { status: 422 }))),
  );
  await expect(request('/chat', z.string())).rejects.toBeInstanceOf(InputValidationError);
  await expect(request('/chat', z.string())).rejects.toThrow(MESSAGE_LIMIT_HINT);
  await expect(resourceRequest('/resource', z.string())).rejects.toBeInstanceOf(ApiError);
});

it('reports non-JSON failures with their HTTP status', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('Bad gateway', { status: 502 })));
  await expect(resourceRequest('/resource', z.string())).rejects.toMatchObject({
    status: 502,
    code: null,
  });
});

it('validates successful responses at the transport boundary', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ unexpected: true })));
  await expect(request('/resource', z.object({ name: z.string() }))).rejects.toThrow(
    'Приложению не удалось прочитать ответ сервера.',
  );
});

it('preserves explicit upload content types and other request headers', async () => {
  const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json('uploaded'));
  vi.stubGlobal('fetch', fetch);
  await request('/documents', z.string(), {
    method: 'POST',
    body: 'bytes',
    headers: { 'Content-Type': 'text/plain', 'X-Request-ID': 'upload-1' },
  });
  const init = fetch.mock.calls[0]?.[1];
  expect(new Headers(init?.headers).get('Content-Type')).toBe('text/plain');
  expect(new Headers(init?.headers).get('X-Request-ID')).toBe('upload-1');
});
