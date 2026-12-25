import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query';
import { documentsApi } from '../resources/documents';
import { useTaskScope, type TaskScope } from '../scope/task-context';
import { taskKeys } from './query-keys';

export const documentListOptions = (scope: TaskScope) =>
  queryOptions({
    queryKey: taskKeys(scope.key).documents(),
    queryFn: () => documentsApi(scope).documentList(true),
  });

export function useDocumentArchive() {
  const scope = useTaskScope();
  const client = useQueryClient();
  const keys = taskKeys(scope.key);
  return useMutation({
    mutationFn: documentsApi(scope).setArchive,
    retry: false,
    // A lost response can follow a successful write. Re-read the same task
    // without guessing whether selection or history has changed.
    onSettled: () =>
      Promise.all([
        // Archive state belongs to the cards. Versions and their order stay immutable.
        client.invalidateQueries({ queryKey: keys.documents(), exact: true }),
        client.invalidateQueries({ queryKey: keys.overview() }),
      ]),
  });
}

export const documentVersionOptions = (scope: TaskScope, versionId: string) =>
  queryOptions({
    queryKey: taskKeys(scope.key).documentVersion(versionId),
    queryFn: () => documentsApi(scope).readVersion(versionId),
    retry: false,
    staleTime: Infinity,
  });

export const documentVersionsOptions = (scope: TaskScope, fileId: string | undefined) =>
  queryOptions({
    queryKey: taskKeys(scope.key).documentVersions(fileId),
    queryFn: () => documentsApi(scope).documentVersions(fileId!),
    enabled: Boolean(fileId),
    retry: false,
  });

export const parsedDocumentOptions = (scope: TaskScope, versionId: string) =>
  queryOptions({
    queryKey: taskKeys(scope.key).parsedDocument(versionId),
    queryFn: () => documentsApi(scope).parsedVersion(versionId),
  });
