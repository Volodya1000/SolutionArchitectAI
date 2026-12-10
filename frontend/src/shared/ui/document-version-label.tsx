import { useDocumentVersionLabel } from './use-document-version-label';

export function DocumentVersionLabel({ versionId }: { versionId: string }) {
  const { label } = useDocumentVersionLabel(versionId);
  return <>{label}</>;
}
