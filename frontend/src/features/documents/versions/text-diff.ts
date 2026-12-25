import { diffArrays, diffWordsWithSpace } from 'diff';

export type TextChange = { before: string; after: string };
export type Token = { value: string; added?: boolean; removed?: boolean };

// Bound edit distance as well as input size. A wholesale rewrite can be quadratic.
const limits = { maxEditLength: 700, timeout: 170 };
const lines = (text: string) => text.split(/\r\n?|\n/u);

export function changedPassages(before: string, after: string): TextChange[] | null {
  if (before === after) return [];
  if (before.length + after.length > 1_600_000) return null;
  const diff = diffArrays(lines(before), lines(after), limits);
  if (!diff) return null;
  const changes: TextChange[] = [];
  let removed: string[] = [];
  let added: string[] = [];
  const flush = () => {
    if (removed.length || added.length) {
      changes.push({ before: removed.join('\n'), after: added.join('\n') });
    }
    removed = [];
    added = [];
  };
  for (const group of diff) {
    if (group.removed) removed = group.value;
    else if (group.added) added = group.value;
    else flush();
  }
  flush();
  return changes;
}

export function changedWords({ before, after }: TextChange): Token[] {
  if (before && after && before.length + after.length < 8000) {
    const tokens = diffWordsWithSpace(before, after, { maxEditLength: 180, timeout: 30 });
    if (tokens) return tokens;
  }
  return [
    { value: before, removed: true },
    { value: after, added: true },
  ];
}
