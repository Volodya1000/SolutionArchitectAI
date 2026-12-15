import { z } from 'zod';
import { ApiError } from '../errors/api-error';
import { errorText } from '../errors/resource-errors';
import { httpRequest } from './http';
export { errorText } from '../errors/resource-errors';

export function resourceRequest<T>(
  path: string,
  schema: z.ZodType<T>,
  init?: RequestInit,
): Promise<T> {
  return httpRequest(
    path,
    schema,
    init,
    ({ status, code, body }) =>
      new ApiError(
        status,
        code,
        code ? reviewErrorText(code, body) : 'Не удалось выполнить запрос. Попробуйте ещё раз.',
      ),
  );
}

function reviewErrorText(code: string, body: unknown): string {
  const budget = z
    .object({
      available_tokens: z.number().int().nonnegative(),
      estimated_tokens: z.number().int().nonnegative(),
    })
    .safeParse(body);
  return (
    errorText(code) +
    (code === 'review_context_too_large' && budget.success
      ? ` Доступно: ${budget.data.available_tokens} токенов; оценка запроса: ${budget.data.estimated_tokens}.`
      : '')
  );
}
