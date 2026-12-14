import { useParams } from 'react-router';
import { TaskScopeProvider } from '../../shared/ui/navigation/task-scope-provider';
import { Workspace } from './workspace';

export function WorkspaceRoute(props: { settings: boolean; canReturn: boolean }) {
  const { taskId } = useParams();
  return taskId ? (
    <TaskScopeProvider key={taskId} taskId={taskId}>
      <Workspace {...props} />
    </TaskScopeProvider>
  ) : (
    <Workspace key="legacy" {...props} />
  );
}
