import { afterEach, expect, it, vi } from 'vitest';
import { z } from 'zod';
import { request } from './client';
import { resourceRequest } from './resource-client';
import { readResponse } from './http';

afterEach(() => vi.unstubAllGlobals());

it.each([200, 409, 502])(
  'preserves cancellation while reading a %s response body',
  async (status) => {
    const controller = new AbortController();
    const cancellation = new DOMException('Cancelled while reading', 'AbortError');
    const body = new ReadableStream<Uint8Array>({
      start(stream) {
        stream.enqueue(new TextEncoder().encode('{"partial":'));
        controller.signal.addEventListener('abort', () => stream.error(cancellation));
      },
    });
    const response = new Response(body, { status });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response));

    const result = resourceRequest('/resource', z.object({ partial: z.boolean() }), {
      signal: controller.signal,
    });
    const caught = result.catch((error: unknown) => error);
    // Headers are available and json() has started, but the body is still incomplete.
    await vi.waitFor(() => expect(response.bodyUsed).toBe(true));
    controller.abort();

    expect(await caught).toBe(cancellation);
  },
);

it.each([200, 422])(
  'preserves a custom abort reason while reading a %s chat response',
  async (status) => {
    const controller = new AbortController();
    const cancellation = new Error('Navigation interrupted the request');
    const response = new Response(
      new ReadableStream<Uint8Array>({
        start(stream) {
          controller.signal.addEventListener('abort', () => stream.error(cancellation));
        },
      }),
      { status },
    );
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response));
    const result = request('/chat', z.string(), { signal: controller.signal });
    const caught = result.catch((error: unknown) => error);
    await vi.waitFor(() => expect(response.bodyUsed).toBe(true));
    controller.abort(cancellation);
    expect(await caught).toBe(cancellation);
  },
);

it('preserves AbortError when reading a response without the original signal', async () => {
  const cancellation = new DOMException('Cancelled', 'AbortError');
  const response = new Response(
    new ReadableStream({
      start(stream) {
        stream.error(cancellation);
      },
    }),
  );
  await expect(readResponse(response, z.string())).rejects.toBe(cancellation);
});

it('keeps network failures distinct from cancellation', async () => {
  const failure = new TypeError('Connection lost');
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(failure));
  await expect(request('/chat', z.string())).rejects.toMatchObject({
    message: 'Не удалось соединиться с приложением. Проверьте подключение и повторите.',
    cause: failure,
  });
});

it('retains a JSON decoding error as the cause of an unreadable successful response', async () => {
  const response = new Response('{');
  const error: unknown = await readResponse(response, z.string()).catch((cause: unknown) => cause);
  expect(error).toBeInstanceOf(Error);
  expect((error as Error).message).toBe('Приложению не удалось прочитать ответ сервера.');
  expect((error as Error).cause).toBeInstanceOf(SyntaxError);
});

it('shows safe context budget values and preserves the typed review failure', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          code: 'review_context_too_large',
          available_tokens: 32256,
          estimated_tokens: 40000,
          diagnostic: 'private context must not be displayed',
        }),
        { status: 409 },
      ),
    ),
  );
  const result = resourceRequest('/review', z.unknown());
  await expect(result).rejects.toMatchObject({ code: 'review_context_too_large' });
  await expect(result).rejects.toThrow('Доступно: 32256 токенов; оценка запроса: 40000.');
  await expect(result).rejects.not.toThrow('private context');
});

it.each([
  'review_schema_invalid',
  'review_evidence_invalid',
  'assumption_support_missing',
  'review_connection',
])('keeps %s distinguishable from context overflow', async (code) => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(new Response(JSON.stringify({ code }), { status: 409 })),
  );
  await expect(resourceRequest('/review', z.unknown())).rejects.toMatchObject({ code });
});
