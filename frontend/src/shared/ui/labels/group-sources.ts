import type { SourceRef } from '../../api/resources/extractions';

export function groupSources(sources: SourceRef[]) {
  const groups = new Map<string, { source: SourceRef; index: number }[]>();
  sources.forEach((source, index) => {
    // Missing identity must not combine unrelated sources under a guessed BRD label.
    const key =
      source.file_id && source.version_id
        ? `${source.file_id}:${source.version_id}`
        : `unknown:${index}`;
    const entries = groups.get(key) ?? [];
    entries.push({ source, index });
    groups.set(key, entries);
  });
  return [...groups.entries()];
}
