import { useQuery } from '@tanstack/react-query';
import { discussionOptions } from '../../../shared/api/queries/discussion-queries';
import { startProposalSchema, type ProposalView } from '../../../shared/api/resources/proposals';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { readStoredCommand } from '../../../shared/storage/stored-command';
import { QueryStatus } from '../../../shared/ui/feedback/query-status';
import { discussionProposalContext, discussionProposalRestriction } from './proposal-draft';
import { ProposalForm, ProposalRecovery } from './proposal-form';

export function ProposalRevision({ taskId, proposal }: { taskId: string; proposal: ProposalView }) {
  const scope = useTaskScope();
  const pending = readStoredCommand(
    `pending-proposal:${taskId}:${proposal.chat_id}:${proposal.proposal_id}`,
    startProposalSchema,
  );
  const available = proposal.actions.includes('revise') || Boolean(pending);
  const subject = useQuery({ ...discussionOptions(scope, proposal.chat_id), enabled: available });
  if (!available) return null;
  const restriction = discussionProposalRestriction(subject.data);
  if (!subject.isSuccess || restriction)
    return (
      <>
        <QueryStatus
          query={subject}
          loading="Открываем основание исходного предложения…"
          failure="Не удалось открыть закреплённое основание исходного предложения."
          retryLabel="Повторить загрузку основания"
        />
        {restriction && (
          <p className="notice error-text" role="alert">
            {restriction}
          </p>
        )}
        {pending && <ProposalRecovery taskId={taskId} parent={proposal} />}
      </>
    );
  const context =
    subject.data?.kind === 'architecture_check'
      ? discussionProposalContext(subject.data)
      : undefined;
  return (
    <ProposalForm taskId={taskId} chatId={proposal.chat_id} parent={proposal} context={context} />
  );
}
