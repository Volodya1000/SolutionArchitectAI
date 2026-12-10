import { sourceAddress } from './discussion-source-address';
import { useQuery } from '@tanstack/react-query';
import { useTaskScope } from '../../shared/api/task-context';
import { useDocumentApi } from '../../shared/api/documents';
import { TaskLink as Link } from '../../shared/ui/task-link';

export function DiscussionVersion({
  versionId,
  fragmentId,
  runId,
  backlink,
}: {
  versionId: string;
  fragmentId: string | null;
  runId: string | null;
  backlink?: string;
}) {
  const { key } = useTaskScope();
  const { readVersion, documentVersions } = useDocumentApi();
  const version = useQuery({
    queryKey: [...key, 'version', versionId],
    queryFn: () => readVersion(versionId),
    retry: false,
  });
  const fileId = version.data?.file_id ?? '';
  const history = useQuery({
    queryKey: [...key, 'documents', fileId, 'versions'],
    queryFn: () => documentVersions(fileId),
    enabled: Boolean(fileId),
    retry: false,
  });
  const ordered = history.data?.toSorted(
    (left, right) =>
      left.uploaded_at.localeCompare(right.uploaded_at) ||
      left.version_id.localeCompare(right.version_id),
  );
  return (
    <Link
      className="text-link discussion-version"
      to={backlink ?? sourceAddress(versionId, fragmentId, runId)}
      aria-label={backlink ? 'Вернуться к источнику' : undefined}
    >
      {backlink ? 'Вернуться к источнику' : 'Источник'} ·{' '}
      {versionLabel(
        version.data?.original_name,
        ordered?.findIndex((item) => item.version_id === versionId),
      )}
    </Link>
  );
}

function versionLabel(originalName: string | undefined, index = -1) {
  if (!originalName || index < 0) return 'закреплённая версия';
  return `${originalName.replace(/\.[^.]+$/, '')} v${index + 1}`;
}
