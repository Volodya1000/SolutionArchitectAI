import { queryOptions } from '@tanstack/react-query';
import { documentsApi } from '../resources/documents';
import type { TaskScope } from '../scope/task-context';
import { taskKeys } from './query-keys';

export const documentListOptions = (scope: TaskScope) =>
  queryOptions({
    queryKey: taskKeys(scope.key).documents(),
    queryFn: () => documentsApi(scope).documentList(),
  });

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
