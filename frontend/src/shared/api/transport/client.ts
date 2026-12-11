import type { z } from 'zod';
import { requestError } from '../errors/request-errors';
import { httpRequest } from './http';
export { readResponse, sendRequest } from './http';

export function request<T>(path: string, schema: z.ZodType<T>, init?: RequestInit): Promise<T> {
  return httpRequest(path, schema, init, requestError);
}
