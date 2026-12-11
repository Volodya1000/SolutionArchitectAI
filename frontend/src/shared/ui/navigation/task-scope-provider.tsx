import { useMemo, type ReactNode } from 'react';
import { TaskContext, createTaskScope } from '../../api/scope/task-context';
export function TaskScopeProvider({ taskId, children }: { taskId: string; children: ReactNode }) {
  const scope = useMemo(() => createTaskScope(taskId), [taskId]);
  return <TaskContext.Provider value={scope}>{children}</TaskContext.Provider>;
}
