import { useParams } from 'react-router';
import { TaskScopeProvider } from '../../shared/ui/navigation/task-scope-provider';
import { Workspace, type WorkspaceProps } from './workspace';

export function WorkspaceRoute(props: WorkspaceProps) {
  const { taskId } = useParams();
  return taskId ? (
    <TaskScopeProvider key={taskId} taskId={taskId}>
      <Workspace {...props} />
    </TaskScopeProvider>
  ) : (
    <Workspace key="legacy" {...props} />
  );
}
