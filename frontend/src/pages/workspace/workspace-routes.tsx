import { useState } from 'react';
import { matchPath, useLocation, useRoutes } from 'react-router';
import { WorkspaceRoute } from './workspace-route';
import { useWorkspaceHistory } from './workspace-history';
import { workspaceSections } from './workspace-sections';

export function WorkspaceRoutes() {
  const location = useLocation();
  const [lastPage, setLastPage] = useState(location);
  const settings =
    matchPath('/model-settings', location.pathname) ??
    matchPath('/tasks/:taskId/model-settings', location.pathname);
  if (!settings && lastPage !== location) setLastPage(location);

  // Only keep the initiating history entry alive. A direct visit has no underlying task page.
  const returning = settings && location.state === lastPage.key;
  const history = useWorkspaceHistory(!!settings);
  const element = (
    <WorkspaceRoute
      history={history}
      settings={!!settings}
      canReturn={!!settings && typeof location.state === 'string'}
    />
  );
  const children = [...workspaceSections, { path: 'model-settings', element: null }];
  return useRoutes(
    [
      { path: '/', element, children },
      { path: '/tasks/:taskId', element, children },
    ],
    returning ? lastPage : location,
  );
}
