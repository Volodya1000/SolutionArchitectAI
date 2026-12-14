import type { SourceRef } from '../../api/resources/extractions';
import { useDocumentVersionLabel } from './use-document-version-label';

export function SourceGroupLabel({
  source,
}: {
  source: Pick<SourceRef, 'fragment_id' | 'version_id'>;
}) {
  if (!source.version_id) return <>Источник без привязки к версии · {source.fragment_id}</>;
  return <VersionLabel versionId={source.version_id} />;
}

function VersionLabel({ versionId }: { versionId: string }) {
  const { version, label } = useDocumentVersionLabel(versionId);
  return <>{version.data ? label : `Версия документа ${versionId}`}</>;
}
