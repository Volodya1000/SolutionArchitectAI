import { useQueries } from '@tanstack/react-query';
import { useDocumentApi } from '../api/documents';
import type { ExtractionSummary } from '../api/extractions';
import { useTaskScope } from '../api/task-context';
import { analysisLabel, documentVersionLabel } from './resource-labels';

export function AnalysisOption({ run }: { run: ExtractionSummary }) {
  const { key } = useTaskScope();
  const { readVersion, documentVersions } = useDocumentApi();
  const versions = useQueries({
    queries: run.version_ids.map((id) => ({
      queryKey: [...key, 'version', id],
      queryFn: () => readVersion(id),
      retry: false,
      staleTime: Infinity,
    })),
  });
  const fileIds = [
    ...new Set(versions.flatMap((version) => (version.data ? [version.data.file_id] : []))),
  ];
  const histories = useQueries({
    queries: fileIds.map((fileId) => ({
      queryKey: [...key, 'documents', fileId, 'versions'],
      queryFn: () => documentVersions(fileId),
      retry: false,
    })),
  });
  const sources = versions.map((version) =>
    version.data
      ? documentVersionLabel(version.data, histories[fileIds.indexOf(version.data.file_id)]?.data)
      : 'Сохранённый источник',
  );
  return (
    <option value={run.id}>
      {[sources.join('; '), analysisLabel(run)].filter(Boolean).join(' · ')}
    </option>
  );
}
