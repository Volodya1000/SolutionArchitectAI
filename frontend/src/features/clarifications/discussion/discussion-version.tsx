import {
  documentVersionOptions,
  documentVersionsOptions,
} from '../../../shared/api/queries/document-queries';
import { sourceAddress } from './discussion-source-address';
import { useQuery } from '@tanstack/react-query';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { TaskLink as Link } from '../../../shared/ui/navigation/task-link';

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
  const scope = useTaskScope();
  const version = useQuery({
    ...documentVersionOptions(scope, versionId),
  });
  const fileId = version.data?.file_id ?? '';
  const history = useQuery({
    ...documentVersionsOptions(scope, fileId),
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
