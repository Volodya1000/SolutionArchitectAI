import { lazy } from 'react';
export const TaskOverview = lazy(() =>
  import('../../features/overview').then((module) => ({ default: module.TaskOverview })),
);
export const WorkspaceChat = lazy(() =>
  import('./workspace-chat').then((module) => ({ default: module.WorkspaceChat })),
);
export const WorkspaceDocuments = lazy(() =>
  import('./workspace-documents').then((module) => ({ default: module.WorkspaceDocuments })),
);
export const Requirements = lazy(() =>
  import('../../features/requirements').then((module) => ({ default: module.Requirements })),
);
export const Repository = lazy(() =>
  import('../../features/repository').then((module) => ({ default: module.Repository })),
);
export const Proposals = lazy(() =>
  import('../../features/proposals').then((module) => ({ default: module.Proposals })),
);
export const ModelWorkspace = lazy(() =>
  import('../../features/model').then((module) => ({ default: module.ModelWorkspace })),
);
export const DecisionMemoryPage = lazy(() =>
  import('../../features/decision-memory').then((module) => ({
    default: module.DecisionMemoryPage,
  })),
);

export const FormalChecksPage = lazy(() =>
  import('../../features/formal-checks').then((module) => ({ default: module.FormalChecksPage })),
);
