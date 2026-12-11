import {
  documentVersionOptions,
  documentVersionsOptions,
} from '../../api/queries/document-queries';
import { useQueries } from '@tanstack/react-query';
import type { ExtractionSummary } from '../../api/resources/extractions';
import { useTaskScope } from '../../api/scope/task-context';
import { analysisLabel, documentVersionLabel } from './resource-labels';

export function AnalysisOption({ run }: { run: ExtractionSummary }) {
  const scope = useTaskScope();
  const versions = useQueries({
    queries: run.version_ids.map((id) => ({
      ...documentVersionOptions(scope, id),
    })),
  });
  const fileIds = [
    ...new Set(versions.flatMap((version) => (version.data ? [version.data.file_id] : []))),
  ];
  const histories = useQueries({
    queries: fileIds.map((fileId) => ({
      ...documentVersionsOptions(scope, fileId),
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
