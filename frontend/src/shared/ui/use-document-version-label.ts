import { useQuery } from '@tanstack/react-query';
import { useDocumentApi } from '../api/documents';
import { useTaskScope } from '../api/task-context';
import { documentVersionLabel } from './resource-labels';

export function useDocumentVersionLabel(versionId: string) {
  const { key } = useTaskScope();
  const { readVersion, documentVersions } = useDocumentApi();
  const version = useQuery({
    queryKey: [...key, 'version', versionId],
    queryFn: () => readVersion(versionId),
    retry: false,
    staleTime: Infinity,
  });
  const fileId = version.data?.file_id;
  const versions = useQuery({
    queryKey: [...key, 'documents', fileId, 'versions'],
    queryFn: () => documentVersions(fileId!),
    enabled: Boolean(fileId),
    retry: false,
  });
  const label = version.data
    ? documentVersionLabel(version.data, versions.data)
    : 'Сохранённая версия BRD';
  return { version, label };
}
