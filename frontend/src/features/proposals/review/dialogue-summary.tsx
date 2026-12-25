import { TaskLink } from '../../../shared/ui/navigation/task-link';
import type { ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { proposalIndexOptions } from '../../../shared/api/queries/workspace-queries';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { ProposalOrigin } from '../proposal-history';
import { ReadableContent } from '../../../shared/ui/content/readable-content';
import { proposalTitle } from './proposal-format';
import { ProposalImpact } from './proposal-impact';
import { reviewAuthor } from './proposal-authorship';
import { ConnectionComparison } from './connection-comparison';

export function DecisionSummary({
  proposal: p,
  children,
}: {
  proposal: ProposalView | undefined;
  children: ReactNode;
}) {
  return (
    <>
      {p && <ConnectionComparison proposal={p} />}
      <section className="dialogue-summary" aria-label="Предмет и решение">
        {p && <DecisionSubject proposal={p} />}
        {children}
      </section>
      {p && <DecisionOutcome proposal={p} />}
    </>
  );
}

function hasActorName(name: string | null | undefined) {
  return Boolean(name && name !== 'Локальный архитектор');
}

function DecisionSubject({ proposal: p }: { proposal: ProposalView }) {
  const subject =
    p.first_design?.design.system.name ??
    (p.design_scope === 'architecture_dialogue'
      ? p.requirement.title
      : proposalTitle(p.request_text));
  const author = reviewAuthor(p);
  return (
    <>
      <div>
        <h3>{subject}</h3>
        <p>
          {author && <>{typeof author === 'string' ? author : 'Ручное уточнение'} · </>}
          {hasActorName(p.author_name) && <>Запрос · {p.author_name} · </>}На основе редакции №
          {p.base_version} ·{' '}
          <time dateTime={p.created_at}>{new Date(p.created_at).toLocaleString('ru-RU')}</time>
        </p>
        {author && typeof author !== 'string' && (
          <details>
            <summary>Идентификатор автора правки</summary>
            <span>Уточнил вручную · {author.manualAuthor}</span>
          </details>
        )}
      </div>
      {hasActorName(p.decision_actor_name) && <span>Решение · {p.decision_actor_name}</span>}
    </>
  );
}
function isFirstArchitecture(p: ProposalView) {
  return p.first_design && 'digest' in p.requirement && !p.requirement.previous?.replaces_draft;
}
function DecisionOutcome({ proposal: p }: { proposal: ProposalView }) {
  const ready = p.status === 'ready';
  return (
    <>
      {p.first_design && p.accepted_version && p.accepted_digest && (
        <AcceptedDiagrams proposal={p} />
      )}
      <ProposalImpact proposal={p} />
      {ready && p.actions.includes('accept') && (
        <p>
          {p.first_design && (
            <>
              Связи пока видны только в предложении. Чтобы добавить схемы и каталоги в итоговые
              артефакты, нажмите «Принять в черновик».{' '}
            </>
          )}
          {isFirstArchitecture(p)
            ? 'Это первая архитектура. Номер редакции учитывает и сохранение требований. '
            : ''}
          Принятие создаст редакцию №{p.base_version + 1} без публикации.{' '}
          {p.actions.includes('reject') && (
            <>Отказ сохранит причину и оставит №{p.base_version} без изменений.</>
          )}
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

function AcceptedDiagrams({ proposal: p }: { proposal: ProposalView }) {
  const snapshot = { kind: 'draft', version: p.accepted_version, digest: p.accepted_digest };
  const model = `/model?snapshot=${encodeURIComponent(JSON.stringify(snapshot))}&view=${p.view_id}&tab=diagram`;
  return (
    <div className="proposal-action-buttons">
      {p.first_design?.design.flows.length ? (
        <TaskLink className="button button-primary" to={model + '&section=data'}>
          Открыть потоки данных
        </TaskLink>
      ) : null}
      {p.first_design?.design.calls.length ? (
        <TaskLink className="button button-outline" to={model + '&section=interactions'}>
          Открыть вызовы систем
        </TaskLink>
      ) : null}
      <TaskLink className="text-link" to={`/artifacts?exportDraft=${p.accepted_version}`}>
        Все артефакты
      </TaskLink>
    </div>
  );
}

export function NextVariants({ proposal, taskId }: { proposal: ProposalView; taskId: string }) {
  const { key } = useTaskScope();
  const index = useQuery(proposalIndexOptions(key, taskId));
  return <ProposalOrigin items={index.data} proposalId={proposal.proposal_id} />;
}
