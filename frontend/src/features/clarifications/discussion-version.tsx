import { useQuery } from '@tanstack/react-query';
import { useTaskScope } from '../../shared/api/task-context';
import { useDocumentApi } from '../../shared/api/documents';
import { TaskLink as Link } from '../../shared/ui/task-link';

export function DiscussionVersion({
  versionId,
  fragmentId,
  runId,
}: {
  versionId: string;
  fragmentId: string | null;
  runId: string | null;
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
  const index = ordered?.findIndex((item) => item.version_id === versionId) ?? -1;
  const name = version.data?.original_name.replace(/\.[^.]+$/, '');
  const label = name && index >= 0 ? `${name} v${index + 1}` : 'закреплённая версия';
  return (
    <Link className="text-link discussion-version" to={sourceAddress(versionId, fragmentId, runId)}>
      Источник · {label}
    </Link>
  );
}

function sourceAddress(versionId: string, fragmentId: string | null, runId: string | null) {
  const query = new URLSearchParams({ version: versionId });
  if (fragmentId) query.set('fragment', fragmentId);
  if (runId) query.set('run', runId);
  return `/documents?${query.toString()}`;
}
