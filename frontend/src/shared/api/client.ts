import { defaultTaskId, taskScopeKey } from './task-address';
import { z } from 'zod';
import {
  zTheme,
  zRunView,
  zChatSnapshot,
  zMessageView,
  zApiFailure,
  zApiValidationIssue,
} from './generated/zod.gen';
import { InputValidationError, MESSAGE_LIMIT_HINT } from './validation';
import { ApiError } from './api-error';

export const scopeKey = taskScopeKey(defaultTaskId);
export {
  zTheme as themeSchema,
  zPreferencesOutput as preferencesSchema,
  zModelStatus as modelStatusSchema,
  zChatView as chatSchema,
  zMessageView as messageSchema,
  zRunView as runSchema,
  zChatSnapshot as snapshotSchema,
  zRunSnapshotEvent as envelopeSchema,
} from './generated/zod.gen';
export type Theme = z.infer<typeof zTheme>;
export type Run = z.infer<typeof zRunView>;
export type Snapshot = z.infer<typeof zChatSnapshot>;
export type Message = z.infer<typeof zMessageView>;
const terminalStatuses: ReadonlySet<Run['status']> = new Set(['completed', 'failed', 'cancelled']);
export const terminal = (run: Run) => terminalStatuses.has(run.status);

export async function request<T>(
  path: string,
  schema: z.ZodType<T>,
  init?: RequestInit,
): Promise<T> {
  const response = await sendRequest(path, init);
  if (!response.ok) {
    if (response.status === 422) throw await validationError(response);
    const body: unknown = await response.json().catch(() => null);
    const error = zApiFailure.safeParse(body);
    throw new ApiError(
      response.status,
      error.success ? error.data.code : null,
      'Не удалось выполнить запрос. Попробуйте ещё раз.',
    );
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

async function validationError(response: Response): Promise<InputValidationError> {
  const body: unknown = await response.json().catch(() => null);
  const result = z
    .object({ detail: z.array(zApiValidationIssue.pick({ loc: true, type: true })) })
    .safeParse(body);
  const tooLong =
    result.success &&
    result.data.detail.some(
      (error) => error.loc.includes('content') && error.type === 'string_too_long',
    );
  return new InputValidationError(tooLong ? MESSAGE_LIMIT_HINT : 'Проверьте введённые данные.');
}

export async function sendRequest(path: string, init?: RequestInit): Promise<Response> {
  try {
    const headers = new Headers(init?.headers);
    if (!headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
    return await fetch(`/api${path}`, { ...init, headers });
  } catch {
    throw new Error('Не удалось соединиться с приложением. Проверьте подключение и повторите.');
  }
}
