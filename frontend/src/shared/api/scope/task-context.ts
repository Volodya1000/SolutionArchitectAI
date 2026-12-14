import { createContext, useContext, useMemo, useCallback } from 'react';
import { useLayoutEffect, useRef } from 'react';
import { useNavigate, type NavigateOptions } from 'react-router';
import { request, sendRequest } from '../transport/client';
import { resourceRequest } from '../transport/resource-client';
import { defaultTaskId, taskClient } from './task-scope';

export function createTaskScope(taskId: string) {
  const api = taskClient(taskId);
  return {
    ...api,
    explicit: true,
    href: (path: string) =>
      path.startsWith('/') && !path.startsWith('/tasks/') && !path.startsWith('/api/')
        ? `/tasks/${encodeURIComponent(taskId)}${path === '/' ? '' : path}`
        : path,
  };
}
export type TaskScope = ReturnType<typeof createTaskScope>;
export const legacyTaskScope: TaskScope = {
  ...createTaskScope(defaultTaskId),
  explicit: false,
  request,
  resource: resourceRequest,
  send: sendRequest,
  url: (path) => `/api${path}`,
  href: (path) => path,
};
export const TaskTitle = createContext<string | undefined>(undefined);
export const TaskContext = createContext<TaskScope>(legacyTaskScope);

export const useTaskScope = () => useContext(TaskContext);
export function useTaskApiFactory<T>(factory: (scope: TaskScope) => T): T {
  const scope = useTaskScope();
  return useMemo(() => factory(scope), [factory, scope]);
}

/** A completed command may update its original cache after its page has been left. */
export function useTaskNavigate() {
  const navigate = useNavigate();
  const scope = useTaskScope();
  const active = useRef(true);
  useLayoutEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  return useCallback(
    (path: string, options?: NavigateOptions) =>
      active.current ? navigate(scope.href(path), options) : Promise.resolve(),
    [navigate, scope],
  );
}
