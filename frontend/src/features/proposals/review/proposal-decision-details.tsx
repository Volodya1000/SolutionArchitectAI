import { type ProposalView } from '../../../shared/api/resources/proposals';
import { OriginalText } from '../../../shared/ui/content/readable-content';
import { rationaleText } from './proposal-format';
import { ProposalOriginalDiagnostics } from './proposal-diagnostics';
export function ProposalTechnical({ proposal }: { proposal: ProposalView }) {
  return (
    <details className="proposal-technical">
      <summary>Технические сведения предложения</summary>
      <p>ID предложения: {proposal.proposal_id}</p>
      <p>Digest базы: {proposal.base_digest}</p>
      <p>Базовый Git HEAD: {proposal.base_head}</p>
      <p>Наблюдавшийся Git HEAD: {proposal.observed_head}</p>
      <p>Digest контекста: {proposal.input_digest ?? 'нет'}</p>
      <p>Digest кандидата: {proposal.candidate_digest ?? 'нет'}</p>
      <p>Digest review: {proposal.review_digest ?? 'нет'}</p>
      <p>Выбранный вид: {proposal.view_id}</p>
      <ProposalOriginalDiagnostics diagnostics={proposal.diagnostics} />
      {proposal.rationale && rationaleText(proposal) !== proposal.rationale && (
        <OriginalText text={proposal.rationale} label="Исходное обоснование" />
      )}
      {proposal.model_profile && (
        <>
          <h4>Профиль модели</h4>
          <pre className="proposal-text">{proposal.model_profile}</pre>
        </>
      )}
      <p>Затронутые объекты: {proposal.affected_ids.join(', ') || 'нет'}</p>
      <p>Затронутые виды: {proposal.affected_views.join(', ') || 'нет'}</p>
      {proposal.accepted_digest && <p>Digest принятого черновика: {proposal.accepted_digest}</p>}
    </details>
  );
}

export function ProposalDecisionAudit({ proposal }: { proposal: ProposalView }) {
  if (!proposal.decision_actor_name && !proposal.decision_actor_id && !proposal.decided_at)
    return null;
  return (
    <section aria-label="Решение архитектора">
      <h4>Решение архитектора</h4>
      <p>
        Решение принял:{' '}
        {proposal.decision_actor_name ?? proposal.decision_actor_id ?? 'автор не указан'}
      </p>
      {proposal.decided_at && (
        <p>
          Время решения:{' '}
          <time aria-label="Время решения" dateTime={proposal.decided_at}>
            {new Date(proposal.decided_at).toLocaleString('ru-RU')}
          </time>
        </p>
      )}
      {proposal.decision_actor_id && (
        <details className="proposal-technical">
          <summary>Идентификатор автора решения</summary>
          <p>{proposal.decision_actor_id}</p>
        </details>
      )}
    </section>
  );
}
