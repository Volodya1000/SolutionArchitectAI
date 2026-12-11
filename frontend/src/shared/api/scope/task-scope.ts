import type { z } from 'zod';
import { request, sendRequest } from '../transport/client';
import { resourceRequest } from '../transport/resource-client';

import { taskScopeKey } from './task-address';
export { defaultTaskId, taskScopeKey } from './task-address';

/** Capture a task once for requests, retries, subscriptions and their cache entries. */
export function taskClient(taskId: string) {
  const prefix = `/tasks/${encodeURIComponent(taskId)}`;
  const path = (resource: string) => `${prefix}${resource}`;
  return {
    taskId,
    key: taskScopeKey(taskId),
    url: (resource: string) => `/api${path(resource)}`,
    send: (resource: string, init?: RequestInit) => sendRequest(path(resource), init),
    request: <T>(resource: string, schema: z.ZodType<T>, init?: RequestInit) =>
      request(path(resource), schema, init),
    resource: <T>(resource: string, schema: z.ZodType<T>, init?: RequestInit) =>
      resourceRequest(path(resource), schema, init),
  };
}
