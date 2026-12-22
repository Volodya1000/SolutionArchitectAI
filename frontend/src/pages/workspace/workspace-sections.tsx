import {
  Checks,
  TaskOverview,
  WorkspaceChat,
  WorkspaceDocuments,
  Requirements,
  Repository,
  Proposals,
  ModelWorkspace,
  DecisionMemoryPage,
} from './lazy-sections';
import type { RouteObject } from 'react-router';
import type { WorkspaceSection } from './workspace-types';
import { RouteContent } from './route-content';

export const workspaceSections = [
  { path: 'artifacts', element: <TaskOverview />, handle: { section: 'artifacts' } },
  { index: true, element: <TaskOverview />, handle: { section: 'overview' } },
  { path: 'chats/:chatId?', element: <WorkspaceChat />, handle: { section: 'chat' } },
  { path: 'documents', element: <WorkspaceDocuments />, handle: { section: 'documents' } },
  { path: 'requirements', element: <Requirements />, handle: { section: 'requirements' } },
  { path: 'questions', element: <Requirements questionsPage />, handle: { section: 'questions' } },
  { path: 'repository', element: <Repository />, handle: { section: 'repository' } },
  { path: 'proposals/:proposalId?', element: <Proposals />, handle: { section: 'proposals' } },
  { path: 'model', element: <ModelWorkspace />, handle: { section: 'model' } },
  { path: 'checks', element: <Checks />, handle: { section: 'checks' } },
  {
    path: 'decisions/:decisionId?',
    element: <DecisionMemoryPage />,
    handle: { section: 'decisions' },
  },
] satisfies (RouteObject & { handle: { section: WorkspaceSection } })[];

for (const route of workspaceSections) route.element = <RouteContent>{route.element}</RouteContent>;
