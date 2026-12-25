import type { DraftView } from '../../shared/api/resources/architecture-entry';

type Model = NonNullable<DraftView['model']>;

export function timeoutSources({ requirements, analysis }: Model) {
  if (!analysis) return { items: requirements, omitted: false };
  const documents = new Set(analysis.sources.map((pin) => pin.document_id));
  const versions = new Set(analysis.sources.map((pin) => pin.version_id));
  // A revision keeps its former requirements for traceability. Only exclude
  // superseded pins for documents represented in the selected analysis.
  let omitted = false;
  const items = requirements.flatMap((item) => {
    const evidence = item.evidence.filter(
      (pin) => !documents.has(pin.document_id) || versions.has(pin.version_id),
    );
    if (evidence.length === item.evidence.length) return [item];
    omitted = true;
    return evidence.length ? [{ ...item, evidence }] : [];
  });
  return { items, omitted };
}
