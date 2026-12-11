import type { z } from 'zod';
import { requestError } from './request-errors';
import { httpRequest } from './transport/http';
export { readResponse, sendRequest } from './transport/http';

export function request<T>(path: string, schema: z.ZodType<T>, init?: RequestInit): Promise<T> {
  return httpRequest(path, schema, init, requestError);
}
