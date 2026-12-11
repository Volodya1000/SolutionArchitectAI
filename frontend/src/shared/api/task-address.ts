export const defaultTaskId = '10000000-0000-4000-8000-000000000002';

export const taskScopeKey = (taskId: string) => ['workspace', 'local', 'task', taskId] as const;

export const scopeKey = taskScopeKey(defaultTaskId);
