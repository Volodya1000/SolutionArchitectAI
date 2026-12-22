import { z } from 'zod';
import type { ProposalView } from '../../../shared/api/resources/proposals';

const entity = z
  .object({ name: z.string().min(1), kind: z.string().optional() })
  .or(z.object({ proposal: z.string().min(1) }));

function nameOf(value: string | null) {
  if (!value) return null;
  try {
    const parsed: unknown = JSON.parse(value);
    const data = entity.safeParse(parsed).data;
    return data && ('name' in data ? data.name : data.proposal);
  } catch {
    return null;
  }
}

function changesIn(proposal: ProposalView, collection: string) {
  return proposal.diff
    .filter((row) => row.path.startsWith(collection + '/'))
    .map((row) => {
      const name = nameOf(row.after) ?? nameOf(row.before) ?? row.path;
      const action = row.after === null ? 'удалить' : row.before === null ? 'добавить' : 'изменить';
      return action + ' ' + name;
    });
}

const compareNames = new Intl.Collator('ru', { numeric: true }).compare;
function groupTitle(path: string, content: string | null) {
  if (path.startsWith('objects/')) return 'Объекты модели';
  if (path.startsWith('views/')) return 'Представления';
  try {
    const parsed: unknown = JSON.parse(content ?? 'null');
    const item = entity.safeParse(parsed).data;
    if (!item || !('name' in item)) return 'Связи модели';
    if (item.kind === 'data_flow') return 'Связи · Потоки данных';
    if (item.kind === 'interaction') return 'Связи · Вызовы систем';
  } catch {
    return 'Связи модели';
  }
  return 'Связи модели';
}
function DesignChanges({ proposal }: { proposal: ProposalView }) {
  const groups = new Map<string, string[]>();
  for (const row of proposal.diff) {
    if (!/^(objects|relationships|views)\//u.test(row.path)) continue;
    const action =
      row.after === null ? 'Удаление' : row.before === null ? 'Добавление' : 'Изменение';
    const title = groupTitle(row.path, row.after ?? row.before) + ' · ' + action;
    const group = groups.get(title) ?? [];
    group.push(nameOf(row.after) ?? nameOf(row.before) ?? row.path);
    groups.set(title, group);
  }
  return Array.from(groups)
    .sort(([a], [b]) => compareNames(a, b))
    .map(([title, names]) => (
      <div key={title}>
        <strong>{title}</strong>
        <ul>
          {names.sort(compareNames).map((name, i) => (
            <li key={i}>{name}</li>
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

export function ProposalImpact({ proposal }: { proposal: ProposalView }) {
  if (!proposal.diff.length) return null;

  const objects = changesIn(proposal, 'objects');
  const links = changesIn(proposal, 'relationships');
  const views = changesIn(proposal, 'views');
  const projections = new Set(proposal.diff.map((row) => row.subject?.projection));
  const risks = proposal.evidence.filter(
    (e) => e.analysis_ref?.kind === 'risk' && e.analysis_ref.status === 'open',
  );
  return (
    <section className="dialogue-impact" aria-label="Последствия изменения">
      <DecisionChanges proposal={proposal} />
      {proposal.first_design ? (
        <details
          open={proposal.diff.some(
            (row) => row.before !== null && /^(objects|relationships|views)\//u.test(row.path),
          )}
        >
          <summary>Что изменится в черновике</summary>
          <DesignChanges proposal={proposal} />
        </details>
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
      {projections.has('data') && <span>Данные и потоки</span>}
      {projections.has('interactions') && <span>Системы и вызовы</span>}
      {projections.has('both') && <span>Общие объекты обеих проекций</span>}
      {proposal.affected_views.length > 0 && (
        <span>Затронуто представлений · {new Set(proposal.affected_views).size}</span>
      )}
      {risks.map((r) => (
        <p className="evidence-warning" key={r.ref}>
          Открытый риск · {r.quote}
        </p>
      ))}
    </section>
  );
}
