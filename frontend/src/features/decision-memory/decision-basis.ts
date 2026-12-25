import type { MemoryEntry } from '../../shared/api/resources/decision-memory';
import type { Extraction } from '../../shared/api/resources/extractions';
import { documentVersionLabel, requirementLabel } from '../../shared/ui/labels/resource-labels';
import { allSources, type MemorySource } from './decision-display';
import type { DecisionBasis } from './use-decision-basis';

function describeSource(source: MemorySource, basis: DecisionBasis) {
  const versions = basis.files.get(source.document_id) ?? [];
  const pinned = versions.find(
    (item) => item.version_id === source.version_id && item.sha256 === source.sha256,
  );
  const latest = pinned && versions[0];
  const newer = latest && latest.version_id !== pinned.version_id ? latest : undefined;
  return {
    fileId: source.document_id,
    id: source.version_id,
    label: pinned ? documentVersionLabel(pinned, versions) : null,
    newer: newer && documentVersionLabel(newer, versions),
    changed: Boolean(newer && newer.sha256 !== source.sha256),
    compareLastTwo: versions[1]?.version_id === source.version_id,
  };
}

function analysisLabels(run: Extraction, basis: DecisionBasis) {
  const labels = [...basis.files.values()].flatMap((versions) =>
    versions
      .filter((item) => run.version_ids.includes(item.version_id))
      .map((item) => documentVersionLabel(item, versions)),
  );
  return labels.join(', ') || 'Анализ от ' + new Date(run.created_at).toLocaleString('ru-RU');
}

function recordedCode(item: MemoryEntry['requirements'][number]) {
  return (
    item.code ||
    /^\s*(?:\|\s*)?(?:\*\*)?([A-ZА-ЯЁ][A-ZА-ЯЁ0-9]{0,11}-[0-9]{1,5})(?=\s|[|:.)*])/u.exec(
      item.original_text,
    )?.[1]
  );
}

function comparisonRows(entry: MemoryEntry, run: Extraction) {
  const originalCodes = entry.requirements.map(recordedCode);
  const candidateCodes = run.requirements.map(requirementLabel);
  return entry.requirements.flatMap((item, index) => {
    const code = originalCodes[index];
    if (!code || originalCodes.indexOf(code) !== originalCodes.lastIndexOf(code)) return [];
    const position = candidateCodes.indexOf(code);
    if (position < 0 || position !== candidateCodes.lastIndexOf(code)) return [];
    const candidate = run.requirements[position]!;
    if (candidate.original_text === item.original_text) return [];
    const sameFile = candidate.sources.some(
      (pin) =>
        pin.status === 'verified' &&
        item.evidence.some((source) => source.document_id === pin.file_id),
    );
    return [{ code, sameFile, before: item.original_text, after: candidate.original_text }];
  });
}

function excludedFromModel(entry: MemoryEntry, basis: DecisionBasis) {
  const versions = basis.model?.version_ids;
  if (!versions?.length) return false;
  return entry.requirements
    .flatMap((item) => item.evidence)
    .some((pin) => {
      if (versions.includes(pin.version_id)) return false;
      const history = basis.files.get(pin.document_id) ?? [];
      return !history.some(
        (file) => versions.includes(file.version_id) && file.sha256 === pin.sha256,
      );
    });
}

function comparisonTargets(
  basis: DecisionBasis,
  other: Extraction | undefined,
  differentModel: boolean,
) {
  return {
    comparison: other && {
      id: other.id,
      differentModel: other.id === basis.model?.id,
      label: analysisLabels(other, basis),
    },
    model:
      differentModel && basis.model && basis.latest
        ? { id: basis.model.id, label: analysisLabels(basis.model, basis) }
        : undefined,
  };
}

export function reviewBasis(entry: MemoryEntry, basis: DecisionBasis) {
  const pins = [
    ...new Map(allSources(entry).map((source) => [source.version_id, source])).values(),
  ];
  const documents = pins.map((source) => describeSource(source, basis));
  const differentModel = excludedFromModel(entry, basis);
  const other = basis.latest ?? (differentModel ? basis.model : undefined);
  const changes = other ? comparisonRows(entry, other) : [];
  const needsReview =
    entry.decision.status === 'accepted' &&
    (!entry.applicable ||
      documents.some((item) => item.changed) ||
      differentModel ||
      changes.some((change) => change.sameFile));
  return {
    documents,
    changes,
    needsReview,
    ...comparisonTargets(basis, other, differentModel),
  };
}
