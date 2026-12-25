import type { ProposalView } from '../../../shared/api/resources/proposals';
import type { FirstDesignBasis } from '../creation/first-design-command';
import { manualConnections } from './proposal-authorship';
import { connectionFields, previousTransport, type Contract } from './semantic-comparison';

type Link = NonNullable<FirstDesignBasis['previous']>['links'][number];
type Review = NonNullable<ProposalView['first_design']>;
type Call = { source: string | undefined; target: string | undefined; name: string };
export type Candidate = Call & { settings: Contract | undefined; parallel: boolean };

function candidates(review: Review): Candidate[] {
  const design = review.design;
  const names = new Map(
    [design.system, ...design.participants].map((item) => [item.key, item.name]),
  );
  return design.calls.map((call) => ({
    source: names.get(call.caller),
    target: names.get(call.target),
    name: call.name,
    parallel: design.calls.some(
      (other) =>
        other.key !== call.key && other.caller === call.caller && other.target === call.target,
    ),
    settings: review.connections?.find((item) => item.call_key === call.key),
  }));
}

function sameDirection(link: Link) {
  return (call: Call | Link) => link.source === call.source && link.target === call.target;
}

// Each new proposal allocates fresh IDs. Never choose a parallel call by position.
function matchingCall(link: Link, old: Link[], next: Candidate[]) {
  const current = next.filter(sameDirection(link));
  if (!current.length) return 'Нет вызова в этом направлении. Сверьте названия участников.';
  if (current.length === 1 && old.length === 1) return current[0]!;
  const sameName = (call: Call | Link) => call.name === link.name;
  const named = current.filter(sameName);
  if (named.length === 1 && old.filter(sameName).length === 1) return named[0]!;
  return 'Несколько вызовов между участниками. Сопоставление неоднозначно.';
}

function fields(before: Contract, after: Contract | undefined, manual: boolean) {
  return connectionFields.flatMap(([key, label]) => {
    const was = String(before[key] ?? '');
    const now = String(after?.[key] ?? '');
    if (!was && !now) return [];
    const changed = was !== now;
    if (!changed && key !== 'port' && !manual) return [];
    return [{ key, label, changed, was, now }];
  });
}

function comparedSettings(link: Link, match: Candidate | string, edited: boolean) {
  const saved = previousTransport(link);
  const matched = typeof match === 'string' ? undefined : match;
  const issue =
    !saved && link.contract.length
      ? 'Прежние параметры сохранены без названий. Сверьте значения вручную.'
      : typeof match === 'string'
        ? match
        : null;
  const values = fields(saved ?? {}, issue ? undefined : matched?.settings, edited);
  return {
    matched,
    issue,
    values,
    changed: issue !== null || values.some((field) => field.changed),
  };
}

function compare(link: Link, old: Link[], next: Candidate[], manual: Call[]) {
  const parallel = old.filter(sameDirection(link));
  const named = parallel.filter((call) => call.name === link.name);
  const edited =
    named.length === 1 &&
    manual.filter(sameDirection(link)).some((call) => call.name === link.name);
  const match = matchingCall(link, parallel, next);
  const direction = link.source + ' → ' + link.target;
  return {
    label: parallel.length > 1 ? direction + ' · ' + link.name : direction,
    edited,
    link,
    ...comparedSettings(link, match, edited),
    original: link.contract,
  };
}

export type ComparisonRow = ReturnType<typeof compare>;

// A shared method and one unchanged endpoint only suggest a possible rename.
// Keep both directions visible as separate rows, even for a unique suggestion.
function related(link: Link, candidate: Candidate) {
  const method = previousTransport(link)?.endpoint;
  return Boolean(
    method &&
    method === candidate.settings?.endpoint &&
    (link.source === candidate.source) !== (link.target === candidate.target),
  );
}

function suggest(
  row: ComparisonRow,
  missing: ComparisonRow[],
  added: Candidate[],
): Candidate | 'ambiguous' | null {
  if (row.matched) return null;
  const options = added.filter((item) => related(row.link, item));
  const [candidate] = options;
  if (!candidate) return null;
  if (options.length !== 1 || missing.filter((item) => related(item.link, candidate)).length !== 1)
    return 'ambiguous';
  return candidate;
}

function pairChanges(rows: ComparisonRow[], current: Candidate[]) {
  const missing = rows.filter((row) => !row.matched);
  const added = current.filter((call) => !rows.some((row) => row.matched === call));
  const groups = rows.map((row) => ({ row, suggestion: suggest(row, missing, added) }));
  return {
    groups,
    extra: added.filter((call) => !groups.some((group) => group.suggestion === call)),
    changed: added.length > 0 || rows.some((row) => row.edited || row.changed),
    manualChange: rows.some((row) => row.edited && row.changed),
  };
}

export function comparedRows(proposal: ProposalView) {
  const basis = proposal.requirement;
  const review = proposal.first_design;
  if (!review || !('digest' in basis) || !basis.previous?.replaces_draft) return null;
  const saved = basis.replaced_draft ?? basis.previous;
  if (saved.source !== 'draft') return pairChanges([], []);
  const manual = manualConnections(proposal.diff);
  const old = saved.links.filter(
    (link) => link.kind === 'interaction' && link.source && link.target,
  );
  const next = candidates(review);
  return pairChanges(
    old.map((link) => compare(link, old, next, manual)),
    next,
  );
}
