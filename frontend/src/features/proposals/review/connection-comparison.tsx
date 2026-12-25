import type { ProposalView } from '../../../shared/api/resources/proposals';
import type { FirstDesignBasis } from '../creation/first-design-command';
import { manualConnections } from './proposal-authorship';
import { connectionFields, previousTransport, type Contract } from './semantic-comparison';

type Link = NonNullable<FirstDesignBasis['previous']>['links'][number];
type Review = NonNullable<ProposalView['first_design']>;
type Call = { source: string | undefined; target: string | undefined; name: string };
type Candidate = Call & { settings: Contract | undefined };

function candidates(review: Review): Candidate[] {
  const design = review.design;
  const names = new Map(
    [design.system, ...design.participants].map((item) => [item.key, item.name]),
  );
  return design.calls.map((call) => ({
    source: names.get(call.caller),
    target: names.get(call.target),
    name: call.name,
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
function compare(link: Link, old: Link[], next: Candidate[], manual: Call[]) {
  const parallel = old.filter(sameDirection(link));
  const named = parallel.filter((call) => call.name === link.name);
  const edited =
    named.length === 1 &&
    manual.filter(sameDirection(link)).some((call) => call.name === link.name);
  const match = matchingCall(link, parallel, next);
  const saved = previousTransport(link);
  const issue =
    !saved && link.contract.length
      ? 'Прежние параметры сохранены без названий. Сверьте значения вручную.'
      : typeof match === 'string'
        ? match
        : null;
  const values = fields(
    saved ?? {},
    issue || typeof match === 'string' ? undefined : match.settings,
    edited,
  );
  const direction = link.source + ' → ' + link.target;
  return {
    label: parallel.length > 1 ? direction + ' · ' + link.name : direction,
    edited,
    issue,
    values,
    original: link.contract,
    changed: issue !== null || values.some((field) => field.changed),
  };
}

function Connection({ row }: { row: ReturnType<typeof compare> }) {
  const stable = row.values.filter(
    (value) => !value.changed && value.key !== 'port' && value.key !== 'security',
  );
  return (
    <div role="group" aria-label={row.label}>
      <strong>{row.label}</strong>
      {row.edited && <span className="manual-connection">Правили вручную</span>}
      {row.issue && <p>{row.issue}</p>}
      {row.issue && !row.values.length && <p>{row.original.join(' · ')}</p>}
      {row.values
        .filter((value) => !stable.includes(value))
        .map(({ label, was, now, changed }) => (
          <div key={label}>
            {label}{' '}
            {row.issue ? (
              was
            ) : changed ? (
              <>
                <del>{was || 'не указано'}</del> → <ins>{now || 'не указано'}</ins>
              </>
            ) : (
              <>{was} без изменений</>
            )}
          </div>
        ))}
      {stable.length > 0 && (
        <small>
          Без изменений · {stable.map(({ label, was }) => label + ' ' + was).join(' · ')}
        </small>
      )}
    </div>
  );
}

function comparedRows(proposal: ProposalView) {
  const basis = proposal.requirement;
  const review = proposal.first_design;
  if (!review || !('digest' in basis) || !basis.previous?.replaces_draft) return null;
  const saved = basis.replaced_draft ?? basis.previous;
  if (saved.source !== 'draft') return [];
  const manual = manualConnections(proposal.diff);
  const old = saved.links.filter(
    (link) => link.kind === 'interaction' && link.source && link.target,
  );
  const next = candidates(review);
  return old.map((link) => compare(link, old, next, manual));
}

export function ConnectionComparison({ proposal }: { proposal: ProposalView }) {
  if (!['ready', 'accepted'].includes(proposal.status)) return null;
  const rows = comparedRows(proposal);
  if (!rows) return null;
  const affected = rows.some((row) => row.edited || row.changed);
  if (!affected && proposal.accepted_version) return null;
  return (
    <section className="connection-comparison" aria-label="Настройки соединений">
      {proposal.accepted_version ? (
        <h3>
          Настройки соединений · редакции №{proposal.base_version} и №{proposal.accepted_version}
        </h3>
      ) : (
        <>
          <h3>Принятие заменит схему и её решения</h3>
          <p>
            Редакция №{proposal.base_version} останется в истории. Ручные правки не переносятся
            автоматически.
          </p>
        </>
      )}
      {affected && (
        <div className="compared-connections">
          {rows.map((row, index) => (
            <Connection key={index} row={row} />
          ))}
        </div>
      )}
      {!proposal.accepted_version && rows.some((row) => row.edited && row.changed) && (
        <p>
          Если нужно сохранить прежние настройки, отклоните вариант или повторите правку после
          принятия.
        </p>
      )}
    </section>
  );
}
