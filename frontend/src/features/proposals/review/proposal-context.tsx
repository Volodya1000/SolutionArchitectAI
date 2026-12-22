import { useTaskScope } from '../../../shared/api/scope/task-context';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { useProposalQueries } from '../hooks/use-proposal-queries';

export function ProposalContext({ proposalId }: { proposalId: string }) {
  const { taskId } = useTaskScope();
  const { review } = useProposalQueries(taskId, proposalId);
  if (!review.isSuccess) return null;
  const p = review.data;
  return (
    <section className="surface-card chat-attention">
      <h2>{p.first_design ? 'Архитектура' : 'Предмет предложения'}</h2>
      <strong>{p.first_design?.design.system.name ?? p.requirement.title}</strong>
      <TaskLink to={'/proposals/' + p.proposal_id}>
        {p.first_design ? 'Состав и связи проекта' : 'Базовая редакция №' + p.base_version}
      </TaskLink>
      {p.first_design && p.status === 'ready' && (
        <p>Схемы появятся после принятия предложения в черновик.</p>
      )}
    </section>
  );
}
