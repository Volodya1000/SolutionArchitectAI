import type { ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { proposalIndexOptions } from '../../../shared/api/queries/workspace-queries';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { ProposalOrigin } from '../proposal-history';
import { ReadableContent } from '../../../shared/ui/content/readable-content';
import { reviewAuthor } from './proposal-authorship';

export function DecisionSummary({
  proposal: p,
  children,
}: {
  proposal: ProposalView;
  children: ReactNode;
}) {
  const rows = p.diff.filter((row) => row.subject);
  const author = reviewAuthor(p);
  const ready = p.status === 'ready';
  return (
    <>
      <section className="dialogue-summary" aria-label="Предмет и решение">
        <div>
          <strong>{p.requirement.title}</strong>
          <p>
            {author && <>{author} · </>}Запрос · {p.author_name} · Основа №{p.base_version}
          </p>
        </div>
        {p.decision_actor_name && <span>Решение · {p.decision_actor_name}</span>}
        {children}
      </section>
      {rows.length > 0 && (
        <p className="dialogue-impact">
          Изменения по схемам · Данные и потоки —{' '}
          {rows.filter((row) => row.subject?.projection === 'data').length} · Вызовы —{' '}
          {rows.filter((row) => row.subject?.projection === 'interactions').length} · Общие объекты
          — {rows.filter((row) => row.subject?.projection === 'both').length}
        </p>
      )}
      {ready && p.actions.includes('accept') && (
        <p>
          Принятие создаст черновик №{p.base_version + 1} без публикации. Отказ сохранит причину и
          оставит №{p.base_version} без изменений.
        </p>
      )}
      {p.unknown_conditions.length > 0 && (
        <p className="evidence-warning">
          Проверьте допущения и открытые условия · {p.unknown_conditions.length}
        </p>
      )}
      {p.reason && (
        <>
          <h4>Причина решения</h4>
          <ReadableContent text={p.reason} />
        </>
      )}
    </>
  );
}

export function NextVariants({ proposal, taskId }: { proposal: ProposalView; taskId: string }) {
  const { key } = useTaskScope();
  const index = useQuery(proposalIndexOptions(key, taskId));
  return <ProposalOrigin items={index.data} proposalId={proposal.proposal_id} />;
}
