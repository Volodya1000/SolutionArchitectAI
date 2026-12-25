import type { Requirement } from '../../shared/api/resources/extractions';
import { requirementLabel } from '../../shared/ui/labels/resource-labels';

export type RegisterDifference = {
  before?: Requirement;
  after?: Requirement;
  code: string;
  state: 'changed' | 'onlyBefore' | 'onlyAfter' | 'same' | 'ambiguous';
};

function identity(item: Requirement) {
  const sources = item.sources.filter((s) => s.status === 'verified');
  const files = new Set(sources.map((s) => s.file_id));
  const file = files.size === 1 ? sources[0]?.file_id : undefined;
  const code = requirementLabel(item, 0);
  if (!file || code.startsWith('Кандидат №')) return;
  return { code, key: file + '·' + code };
}

function indexByCode(list: Requirement[]) {
  const map = new Map<string, Requirement[]>();
  for (const item of list) {
    const identityKey = identity(item)?.key;
    if (!identityKey) continue;
    const entries = map.get(identityKey);
    if (entries) entries.push(item);
    else map.set(identityKey, [item]);
  }
  return map;
}

function compare(before: Requirement, after: Requirement): RegisterDifference['state'] {
  return before.original_text === after.original_text && before.category === after.category
    ? 'same'
    : 'changed';
}

// Across analyses, the same ID can occur in different documents. Never use display order,
// UUIDs from different runs, lexical similarity or the AI's summary as an identity.
export function compareRequirements(
  left: Requirement[],
  right: Requirement[],
): RegisterDifference[] {
  const old = indexByCode(left);
  const current = indexByCode(right);
  const output: RegisterDifference[] = [];
  left.forEach((before, i) => {
    const key = identity(before)?.key;
    const code = requirementLabel(before, i);
    if (!key || old.get(key)?.length !== 1 || (current.get(key)?.length ?? 0) > 1) {
      output.push({ code, before, state: 'ambiguous' });
      return;
    }
    const after = current.get(key)?.[0];
    output.push(
      after
        ? { code, before, after, state: compare(before, after) }
        : { code, before, state: 'onlyBefore' },
    );
  });
  right.forEach((after, i) => {
    const key = identity(after)?.key;
    const code = requirementLabel(after, i);
    if (!key || current.get(key)?.length !== 1 || (old.get(key)?.length ?? 0) > 1) {
      output.push({ code, after, state: 'ambiguous' });
      return;
    }
    if (!old.has(key)) output.push({ code, after, state: 'onlyAfter' });
  });
  return output;
}
