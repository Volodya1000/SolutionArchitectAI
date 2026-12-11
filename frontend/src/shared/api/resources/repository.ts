import { z } from 'zod';
import { resourceRequest } from '../transport/resource-client';
import { zRepositoryHistory, zRevisionFiles, zDraftView } from '../generated/zod.gen';

export type RepositoryHistory = z.infer<typeof zRepositoryHistory>;
export type RevisionFiles = z.infer<typeof zRevisionFiles>;
export const repositoryHistory = (taskId: string) =>
  resourceRequest(`/tasks/${taskId}/architecture/history`, zRepositoryHistory);
export async function repositoryFiles(taskId: string, sha: string) {
  const result = await resourceRequest(
    `/tasks/${taskId}/architecture/revisions/${sha}/files`,
    zRevisionFiles,
  );
  if (result.revision.task_id !== taskId || result.revision.commit_sha !== sha)
    throw new Error('Снимок относится к другой редакции.');
  return result;
}
export async function repositoryDraft(taskId: string, version: number) {
  const result = await resourceRequest(
    `/tasks/${taskId}/architecture-draft/revisions/${String(version)}`,
    zDraftView,
  );
  if (result.task_id !== taskId || result.version !== version)
    throw new Error('Черновик относится к другой редакции.');
  return result;
}
