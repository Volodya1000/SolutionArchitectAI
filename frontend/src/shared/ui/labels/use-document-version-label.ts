import {
  documentVersionOptions,
  documentVersionsOptions,
} from '../../api/queries/document-queries';
import { useQuery } from '@tanstack/react-query';
import { useTaskScope } from '../../api/scope/task-context';
import { documentVersionLabel } from './resource-labels';

export function useDocumentVersionLabel(versionId: string) {
  const scope = useTaskScope();
  const version = useQuery({
    ...documentVersionOptions(scope, versionId),
  });
  const fileId = version.data?.file_id;
  const versions = useQuery({
    ...documentVersionsOptions(scope, fileId),
    enabled: Boolean(fileId),
    retry: false,
  });
  const label = version.data
    ? documentVersionLabel(version.data, versions.data)
    : 'Сохранённая версия BRD';
  return { version, label };
}
