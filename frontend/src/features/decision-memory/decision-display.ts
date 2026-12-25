import type { MemoryEntry } from '../../shared/api/resources/decision-memory';
import {
  displayText,
  displayTitle,
  displaySegments,
  parseCodedRow,
  sameDisplayText,
} from '../../shared/ui/content/display-text';

export type MemorySource = MemoryEntry['sources'][number];
type NarrativeItem = {
  id: string;
  label: string;
  text: string;
  sourceIds: string[];
  original?: string;
  summary?: string;
};
export type DecisionDisplay = {
  title: string;
  reason: string;
  requirements: NarrativeItem[];
  rules: NarrativeItem[];
  alternative: string;
  sources: { source: MemorySource; text: string }[];
};

function narrativeText(value: string, labeledCodes: readonly (string | null)[] = []): string {
  const normalized = displayText(
    displaySegments(value)
      .map((segment) =>
        segment.code
          ? segment.text
          : segment.text.replace(/\|[^|\n]+\|[^|\n]+\|/gu, (row) => {
              const parsed = parseCodedRow(row);
              if (!parsed) return row;
              return labeledCodes.includes(parsed.code)
                ? parsed.text
                : `${parsed.code}: ${parsed.text}`;
            }),
      )
      .join(''),
  );
  const code = labeledCodes.find((label) => label && normalized.startsWith(label));
  if (!code) return normalized;
  const body = normalized.slice(code.length);
  return /^[.:)]\s+\S/u.test(body) ? body.slice(1).trimStart() : normalized;
}

export function decisionTitle(entry: MemoryEntry): string {
  let title = entry.display_title;
  for (const requirement of entry.requirements) {
    if (!requirement.code) continue;
    for (const separator of [': ', ' · ', ' — ', ' – ']) {
      const suffix = `${separator}${requirement.code}`;
      if (title.endsWith(suffix)) title = title.slice(0, -suffix.length).trim();
    }
  }
  return displayTitle(title.replace(/\s+/gu, ' '), 'Архитектурное решение', Infinity);
}

function repeatedGeneratedReason(entry: MemoryEntry): boolean {
  return entry.requirements.some((requirement) => {
    const reason = `Подтверждённая обязанность выбранного компонента: ${requirement.normalized_text}`;
    const verified = requirement.evidence.some(
      (source) =>
        source.evidence_status === 'verified' && source.quote === requirement.normalized_text,
    );
    const referenced = entry.decision.requirement_refs.some(
      (ref) => ref.id === requirement.id && ref.revision === requirement.revision,
    );
    return (
      verified &&
      referenced &&
      entry.rationale === reason &&
      entry.decision.subject_refs.some(
        (subject) =>
          entry.decision.proposal ===
          `Component [${subject.id}] is responsible for requirement [${requirement.id}] revision ${requirement.revision}: ${requirement.normalized_text}\n${reason}`,
      )
    );
  });
}

export function allSources(entry: MemoryEntry): MemorySource[] {
  const sources = [
    ...entry.requirements.flatMap((item) => item.evidence),
    ...entry.rules.flatMap((item) => item.evidence),
    ...entry.sources,
  ];
  return sources.filter(
    (source, index) => sources.findIndex((item) => item.id === source.id) === index,
  );
}

/** Only a complete, identical quote from the same bound source is redundant. */
function repeatedBoundQuote(source: MemorySource, entry: MemoryEntry): boolean {
  const requirements = entry.requirements.filter((item) =>
    item.evidence.some((pin) => pin.id === source.id),
  );
  const rules = entry.rules.filter((item) => item.evidence.some((pin) => pin.id === source.id));
  return (
    requirements.some(
      (item) =>
        sameBoundText(source.quote ?? '', item.normalized_text, item.code) ||
        sameBoundText(source.quote ?? '', item.original_text, item.code),
    ) || rules.some((item) => sameBoundText(source.quote ?? '', item.text, item.code))
  );
}

function sameBoundText(left: string, right: string, code: string | null): boolean {
  const row = parseCodedRow(left);
  const ground = parseCodedRow(right);
  if (row && row.code !== code) return false;
  if (ground && ground.code !== code) return false;
  if ([left, right].some((text) => displaySegments(text).some((segment) => segment.code)))
    return left === right;
  return sameDisplayText(narrativeText(left, [code]), narrativeText(right, [code]));
}

export function decisionDisplay(entry: MemoryEntry): DecisionDisplay {
  const requirements = entry.requirements.map((item) => ({
    id: item.id,
    label: item.code ?? 'Требование',
    sourceIds: item.evidence.map((source) => source.id),
    text: narrativeText(item.normalized_text, [item.code]),
    original: sameBoundText(item.normalized_text, item.original_text, item.code)
      ? ''
      : narrativeText(item.original_text, [item.code]),
  }));
  const rules = entry.rules.map((item) => ({
    id: item.id,
    label: item.code ?? 'Правило',
    sourceIds: item.evidence.map((source) => source.id),
    summary: sameBoundText(item.summary, item.text, item.code)
      ? ''
      : narrativeText(item.summary, [item.code]),
    text: narrativeText(item.text, [item.code]),
  }));
  const sources = allSources(entry).map((source) => ({
    source,
    text: repeatedBoundQuote(source, entry) ? '' : narrativeText(source.quote ?? ''),
  }));
  return {
    title: decisionTitle(entry),
    reason: repeatedGeneratedReason(entry) ? '' : narrativeText(entry.rationale),
    requirements,
    alternative: narrativeText(entry.decision.alternative),
    rules,
    sources,
  };
}
