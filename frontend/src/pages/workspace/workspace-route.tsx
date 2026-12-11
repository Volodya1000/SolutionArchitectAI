import { useParams } from 'react-router';
import { TaskScopeProvider } from '../../shared/ui/navigation/task-scope-provider';
import { Workspace } from './workspace';

export function WorkspaceRoute() {
  const { taskId } = useParams();
  return taskId ? (
    <TaskScopeProvider key={taskId} taskId={taskId}>
      <Workspace />
    </TaskScopeProvider>
  ) : (
    <Workspace key="legacy" />
  );
}
