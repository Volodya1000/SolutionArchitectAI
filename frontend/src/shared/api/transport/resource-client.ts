import type { z } from 'zod';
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
    ({ status, code }) =>
      new ApiError(
        status,
        code,
        code ? errorText(code) : 'Не удалось выполнить запрос. Попробуйте ещё раз.',
      ),
  );
}
