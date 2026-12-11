import { useRoutes } from 'react-router';
import { WorkspaceRoute } from './workspace-route';
import { workspaceSections } from './workspace-sections';

export function WorkspaceRoutes() {
  return useRoutes([
    { path: '/', element: <WorkspaceRoute />, children: workspaceSections },
    { path: '/tasks/:taskId', element: <WorkspaceRoute />, children: workspaceSections },
  ]);
}
