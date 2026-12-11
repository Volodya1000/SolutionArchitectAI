import type { z } from 'zod';
import { zApiFailure } from '../generated/zod.gen';

export type HttpFailure = { status: number; code: string | null; body: unknown };

export async function httpRequest<T>(
  path: string,
  schema: z.ZodType<T>,
  init: RequestInit | undefined,
  errorFor: (failure: HttpFailure) => Error,
): Promise<T> {
  const response = await sendRequest(path, init);
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const parsed = zApiFailure.safeParse(body);
    throw errorFor({
      status: response.status,
      code: parsed.success ? parsed.data.code : null,
      body,
    });
  }
  return readResponse(response, schema);
}

export async function readResponse<T>(response: Response, schema: z.ZodType<T>): Promise<T> {
  try {
    const data: unknown = await response.json();
    return schema.parse(data);
  } catch (cause) {
    throw new Error('Приложению не удалось прочитать ответ сервера.', { cause });
  }
}

export async function sendRequest(path: string, init?: RequestInit): Promise<Response> {
  try {
    const headers = new Headers(init?.headers);
    if (!headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
    return await fetch(`/api${path}`, { ...init, headers });
  } catch (cause) {
    if (init?.signal?.aborted) throw cause;
    throw new Error('Не удалось соединиться с приложением. Проверьте подключение и повторите.', {
      cause,
    });
  }
}
