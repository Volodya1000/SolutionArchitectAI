import { useDocumentVersionLabel } from '../../shared/ui/labels/use-document-version-label';
import type { MemorySource } from './decision-display';
import { sourceName, sourceCaption } from './source-label';

export function VersionedSourceLabel({
  source,
  position,
}: {
  source: MemorySource;
  position: number;
}) {
  const { version, label } = useDocumentVersionLabel(source.version_id);
  return version.isSuccess ? (
    <>
      {label} · {sourceCaption(source, position)}
    </>
  ) : (
    <>
      {sourceName(source)} · снимок {position + 1}
    </>
  );
}
