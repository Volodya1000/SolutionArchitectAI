import { z } from 'zod';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { assignmentSummary } from './assignment-summary';

const entity = z
  .object({ name: z.string().min(1), kind: z.string().optional() })
  .or(z.object({ proposal: z.string().min(1) }));

function nameOf(value: string | null, row: ProposalView['diff'][number], proposal: ProposalView) {
  if (!value) return null;
  try {
    const parsed: unknown = JSON.parse(value);
    const data = entity.safeParse(parsed).data;
    if (!data || 'name' in data) return data?.name;
    return assignmentSummary(proposal, row, parsed) ?? data.proposal;
  } catch {
    return null;
  }
}

function changesIn(proposal: ProposalView, collection: string) {
  return proposal.diff
    .filter((row) => row.path.startsWith(collection + '/'))
    .map((row) => {
      const name =
        nameOf(row.after, row, proposal) ?? nameOf(row.before, row, proposal) ?? row.path;
      const action = row.after === null ? 'удалить' : row.before === null ? 'добавить' : 'изменить';
      return action + ' ' + name;
    });
}

const compareNames = new Intl.Collator('ru', { numeric: true }).compare;
function DesignChanges({ proposal }: { proposal: ProposalView }) {
  const design = proposal.first_design?.design;
  if (!design) return null;
  const names = new Map(
    [design.system, ...design.participants, ...design.datasets].map((item) => [
      item.key,
      item.name,
    ]),
  );
  const groups: [string, string[]][] = [
    ['Добавлены объекты модели', [...names.values()]],
    ['Добавлено представление', [design.system.name]],
    [
      'Добавлены вызовы систем',
      design.calls.map((c) => names.get(c.caller) + ' → ' + names.get(c.target) + ' · ' + c.name),
    ],
    [
      'Добавлены потоки данных',
      design.flows.map(
        (f) =>
          names.get(f.source) +
          ' → ' +
          names.get(f.target) +
          ' · ' +
          f.data.map((k) => names.get(k)).join(', '),
      ),
    ],
  ];
  return groups
    .filter(([, items]) => items.length)
    .map(([title, items]) => (
      <div key={title}>
        <strong>{title}</strong>
        <ul>
          {items.sort(compareNames).map((item, i) => (
            <li key={i}>{item}</li>
          ))}
        </ul>
      </div>
    ));
}
function DecisionChanges({ proposal }: { proposal: ProposalView }) {
  if (proposal.dialogue_plan || proposal.first_design) return null;
  const decisions = changesIn(proposal, 'decisions');
  return decisions.length > 0 ? <p>Решения · {decisions.join(', ')}</p> : null;
}

function ProjectionImpact({ proposal }: { proposal: ProposalView }) {
  if (proposal.first_design) {
    const design = proposal.first_design.design;
    return (
      <>
        <span>Вызовы систем · {design.calls.length}</span>
        <span>Потоки данных · {design.flows.length}</span>
      </>
    );
  }
  const projections = new Set(proposal.diff.map((row) => row.subject?.projection));
  return (
    <>
      {projections.has('data') && <span>Данные и потоки</span>}
      {projections.has('interactions') && <span>Системы и вызовы</span>}
      {projections.has('both') && <span>Общие объекты обеих проекций</span>}
      {proposal.affected_views.length > 0 && (
        <span>Затронуто представлений · {new Set(proposal.affected_views).size}</span>
      )}
    </>
  );
}
function hasComparison(proposal: ProposalView) {
  return 'previous' in proposal.requirement && proposal.requirement.previous;
}
export function ProposalImpact({ proposal }: { proposal: ProposalView }) {
  if (!proposal.diff.length) return null;

  const objects = changesIn(proposal, 'objects');
  const links = changesIn(proposal, 'relationships');
  const views = changesIn(proposal, 'views');

  const risks = proposal.evidence.filter(
    (e) => e.analysis_ref?.kind === 'risk' && e.analysis_ref.status === 'open',
  );
  return (
    <section className="dialogue-impact" aria-label="Последствия изменения">
      <DecisionChanges proposal={proposal} />
      {proposal.first_design ? (
        !hasComparison(proposal) && (
          <details>
            <summary>Что изменится в черновике</summary>
            <DesignChanges proposal={proposal} />
          </details>
        )
      ) : (
        <>
          {objects.length > 0 && (
            <p>
              Объекты ({objects.length}) · {objects.join(', ')}
            </p>
          )}
          {links.length > 0 && (
            <p>
              Связи ({links.length}) · {links.join(', ')}
            </p>
          )}
          {views.length > 0 && <p>Представления · {views.join(', ')}</p>}
        </>
      )}
      <ProjectionImpact proposal={proposal} />
      {risks.map((r) => (
        <p className="evidence-warning" key={r.ref}>
          Открытый риск · {r.quote}
        </p>
      ))}
    </section>
  );
}
