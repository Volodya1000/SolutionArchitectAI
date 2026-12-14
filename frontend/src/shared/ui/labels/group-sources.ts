import type { SourceRef } from '../../api/resources/extractions';

export function groupSources<T extends Pick<SourceRef, 'file_id' | 'version_id'>>(sources: T[]) {
  const groups = new Map<string, { source: T; index: number }[]>();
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
