import { z } from 'zod';
import { ApiError } from './api-error';
import { zApiValidationIssue } from '../generated/zod.gen';
import type { HttpFailure } from '../transport/http';
import { InputValidationError, MESSAGE_LIMIT_HINT } from './validation';

export function requestError({ status, code, body }: HttpFailure): Error {
  if (status !== 422)
    return new ApiError(status, code, 'Не удалось выполнить запрос. Попробуйте ещё раз.');
  const result = z
    .object({ detail: z.array(zApiValidationIssue.pick({ loc: true, type: true })) })
    .safeParse(body);
  const tooLong =
    result.success &&
    result.data.detail.some(
      (issue) => issue.loc.includes('content') && issue.type === 'string_too_long',
    );
  return new InputValidationError(tooLong ? MESSAGE_LIMIT_HINT : 'Проверьте введённые данные.');
}
