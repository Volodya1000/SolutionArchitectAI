import { useDocumentVersionLabel } from '../../shared/ui/labels/use-document-version-label';
import type { MemorySource } from './decision-display';
import { sourceName, sourceLocation } from './source-label';

export function VersionedSourceLabel({
  source,
  position,
}: {
  source: MemorySource;
  position: number;
}) {
  const { version, label } = useDocumentVersionLabel(source.version_id);
  return (
    <>
      {version.isSuccess ? label : `${sourceName(source)} · снимок ${position + 1}`} ·{' '}
      {sourceLocation(source)}
    </>
  );
}
