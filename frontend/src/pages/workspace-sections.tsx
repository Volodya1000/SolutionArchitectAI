import type { RouteObject } from 'react-router';
import { DecisionMemoryPage } from '../features/decision-memory';
import { ModelWorkspace } from '../features/model';
import { TaskOverview } from '../features/overview';
import { Proposals } from '../features/proposals';
import { Repository } from '../features/repository';
import { Requirements } from '../features/requirements';
import { WorkspaceChat, WorkspaceDocuments, type WorkspaceSection } from './workspace-content';

export const workspaceSections = [
  { index: true, element: <TaskOverview />, handle: { section: 'overview' } },
  { path: 'chats/:chatId?', element: <WorkspaceChat />, handle: { section: 'chat' } },
  { path: 'documents', element: <WorkspaceDocuments />, handle: { section: 'documents' } },
  { path: 'requirements', element: <Requirements />, handle: { section: 'requirements' } },
  { path: 'questions', element: <Requirements questionsPage />, handle: { section: 'questions' } },
  { path: 'repository', element: <Repository />, handle: { section: 'repository' } },
  { path: 'proposals/:proposalId?', element: <Proposals />, handle: { section: 'proposals' } },
  { path: 'model', element: <ModelWorkspace />, handle: { section: 'model' } },
  {
    path: 'decisions/:decisionId?',
    element: <DecisionMemoryPage />,
    handle: { section: 'decisions' },
  },
] satisfies (RouteObject & { handle: { section: WorkspaceSection } })[];
