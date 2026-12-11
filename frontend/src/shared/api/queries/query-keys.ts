import type { DiagramSource } from '../resources/diagrams';
import { scopeKey } from '../scope/task-address';

export const taskKeys = (scope: readonly unknown[] = scopeKey) => ({
  formalCheckRuns: () => [...scope, 'formal-check-runs'] as const,
  formalCheckRun: (id: string | null) => [...scope, 'formal-check-run', id] as const,
  formalCheckJournals: () => [...scope, 'formal-check-journal'] as const,
  formalCheckJournal: (source: DiagramSource | undefined, runId: string | null) =>
    [...scope, 'formal-check-journal', source, runId] as const,
  checkEvidenceSources: (versionId: string) =>
    [...scope, 'check-evidence-sources', versionId] as const,
  documents: () => [...scope, 'documents'] as const,
  documentVersions: (fileId: string | undefined) =>
    [...scope, 'documents', fileId, 'versions'] as const,
  documentVersion: (id: string) => [...scope, 'version', id] as const,
  parsedDocument: (id: string) => [...scope, 'parsed', id] as const,
  extraction: (id: string) => [...scope, 'extraction', id] as const,
  extractionHistory: () => [...scope, 'extraction-history'] as const,
  extractionStatus: (id: string) => [...scope, 'extraction-status', id] as const,
  discussion: (id: string) => [...scope, 'discussion', id] as const,
  chats: () => [...scope, 'chats'] as const,
  chat: (id: string) => [...scope, 'chat', id] as const,
  overview: () => [...scope, 'overview'] as const,
  architectureEntry: () => [...scope, 'architecture-entry'] as const,
  architectureStatus: (taskId: string) => [...scope, 'architecture-status', taskId] as const,
  repositoryHistory: () => [...scope, 'repository-history'] as const,
  diagramSources: (taskId: string) => [...scope, 'diagram-sources', taskId] as const,
  diagramViews: (taskId: string, source: DiagramSource | undefined) =>
    [...scope, 'diagram-views', taskId, source] as const,
  diagramMessages: (taskId: string, chatId: string) =>
    [...scope, 'diagram-messages', taskId, chatId] as const,
  publicationOperation: (taskId: string, id: string | undefined) =>
    [...scope, 'publication-operation', taskId, id] as const,
  proposalIndex: () => [...scope, 'proposal-index'] as const,
  proposalChoices: (key?: string) =>
    key === undefined
      ? ([...scope, 'proposal-choices'] as const)
      : ([...scope, 'proposal-choices', key] as const),
  proposalMessages: (taskId: string, chatId: string) =>
    [...scope, 'proposal-messages', taskId, chatId] as const,
  proposalProgress: (taskId: string, id: string) =>
    [...scope, 'proposal-progress', taskId, id] as const,
  proposal: (taskId: string, id: string) => [...scope, 'proposal', taskId, id] as const,
  sketches: (taskId: string, chatId: string) => [...scope, 'sketches', taskId, chatId] as const,
  sketch: (taskId: string, id: string) => [...scope, 'sketch', taskId, id] as const,
});
