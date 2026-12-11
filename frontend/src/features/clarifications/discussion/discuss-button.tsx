import { useTaskNavigate } from '../../../shared/api/scope/task-context';

import { MessageSquare } from 'lucide-react';
import {
  discussionCommandSchema,
  type DiscussionSubject,
  useDiscussionApi,
} from '../../../shared/api/resources/discussions';
import { useInvalidateClarifications } from '../../../shared/api/queries/use-clarifications';
import { Button } from '../../../shared/ui/button';
import { usePersistedCommand } from '../commands/use-persisted-command';

type DiscussProps = { subject: DiscussionSubject; label?: string; openProposal?: boolean };

export function DiscussButton({ subject, label = 'Обсудить', openProposal = false }: DiscussProps) {
  return (
    <DiscussionCommandButton
      key={JSON.stringify(subject)}
      subject={subject}
      label={label}
      openProposal={openProposal}
    />
  );
}

function DiscussionCommandButton({ subject, label, openProposal }: DiscussProps) {
  const { recoverDiscussion, startDiscussion } = useDiscussionApi();
  const navigate = useTaskNavigate();
  const invalidate = useInvalidateClarifications();
  const state = usePersistedCommand({
    key: `discussion:${JSON.stringify(subject)}`,
    schema: discussionCommandSchema,
    recover: recoverDiscussion,
    execute: startDiscussion,
    onSuccess: async (chat) => {
      await invalidate();
      await navigate(`/chats/${encodeURIComponent(chat.id)}${openProposal ? '?proposal=new' : ''}`);
    },
  });
  return (
    <div className="discussion-action">
      <Button
        variant="ghost"
        className="discuss-button"
        disabled={state.mutation.isPending || state.recovery.isFetching || state.recovery.isError}
        onClick={() => state.submit({ operation_id: crypto.randomUUID(), subject })}
      >
        <MessageSquare size={14} aria-hidden="true" />
        {state.pending ? 'Повторить обсуждение' : label}
      </Button>
      {state.mutation.isError && (
        <p className="notice error-text" role="alert">
          {state.mutation.error.message}
        </p>
      )}
      {state.recovery.isError && (
        <p role="alert">
          Не удалось проверить обсуждение.{' '}
          <Button
            onClick={() => {
              void state.recovery.refetch();
            }}
          >
            Проверить операцию
          </Button>
        </p>
      )}
    </div>
  );
}
