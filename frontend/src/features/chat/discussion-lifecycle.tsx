import { discussionOptions } from '../../shared/api/queries/discussion-queries';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import type { z } from 'zod';
import { ApiError } from '../../shared/api/errors/api-error';
import { type Snapshot } from '../../shared/api/contracts/chat-contracts';
import { mergeChatMetadata } from '../../shared/api/contracts/chat-metadata';
import { zChangeDiscussionState, zDiscussionStateView } from '../../shared/api/generated/zod.gen';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { useCommandMutation } from '../../shared/hooks/use-command-mutation';
import { commandOutcomeUnknown } from '../../shared/api/errors/command-errors';

type Command = z.infer<typeof zChangeDiscussionState>;
type Chat = Snapshot['chat'];

export function DiscussionLifecycle({ chat, running }: { chat: Chat; running: boolean }) {
  const scope = useTaskScope();
  const client = useQueryClient();
  const storageKey = `${scope.key.join(':')}:discussion-state:${chat.id}`;
  const { pending, mutation: change } = useCommandMutation({
    key: storageKey,
    schema: zChangeDiscussionState,
    outcomeUnknown: commandOutcomeUnknown,
    execute: (command: Command) =>
      scope.request(`/chats/${chat.id}/state`, zDiscussionStateView, {
        method: 'POST',
        body: JSON.stringify(command),
      }),
    onSuccess: (result) => {
      const apply = (saved: Chat) =>
        mergeChatMetadata(saved, {
          ...saved,
          state: result.state,
          state_revision: result.state_revision,
        });
      client.setQueryData<Snapshot>(taskKeys(scope.key).chat(chat.id), (saved) =>
        saved ? { ...saved, chat: apply(saved.chat) } : saved,
      );
      client.setQueryData<Chat[]>(taskKeys(scope.key).chats(), (saved) =>
        saved?.map((item) => (item.id === chat.id ? apply(item) : item)),
      );
    },
    onSettled: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: taskKeys(scope.key).chat(chat.id) }),
        client.invalidateQueries({ queryKey: taskKeys(scope.key).chats() }),
      ]);
    },
  });
  const closed = chat.state === 'closed';
  return (
    <section className="discussion-lifecycle" aria-label="Состояние темы">
      <div>
        {closed ? <strong>Тема завершена</strong> : <DiscussionHint chatId={chat.id} />}
        {closed && <p>Возобновите тему, чтобы продолжить переписку.</p>}
        {running && <p>Перед завершением дождитесь ответа или остановите генерацию.</p>}
      </div>
      <Button
        variant="outline"
        disabled={change.isPending || (!pending && running)}
        onClick={() =>
          change.mutate(
            pending ?? {
              operation_id: crypto.randomUUID(),
              expected_revision: chat.state_revision,
              state: closed ? 'open' : 'closed',
            },
          )
        }
      >
        {commandLabel(pending, closed)}
      </Button>
      {change.isError && <p role="alert">{stateError(change.error)}</p>}
      {pending && !change.isPending && (
        <p role="status">Результат не подтверждён. Проверьте состояние и повторите действие.</p>
      )}
    </section>
  );
}

function commandLabel(pending: Command | null, closed: boolean) {
  if (pending) return 'Проверить и повторить команду';
  return closed ? 'Возобновить тему' : 'Завершить тему';
}

function stateError(error: Error): string {
  if (error instanceof ApiError) {
    if (error.code === 'discussion_run_active')
      return 'Ответ ещё формируется. Дождитесь его или остановите генерацию.';
    if (error.code === 'discussion_revision_changed')
      return 'Состояние темы уже изменено. Загружено актуальное состояние; повторите нужное действие.';
  }
  return 'Не удалось подтвердить состояние темы. Проверьте подключение и повторите команду.';
}

function DiscussionHint({ chatId }: { chatId: string }) {
  const scope = useTaskScope();
  const { data } = useQuery(discussionOptions(scope, chatId));
  return (
    <span>
      {data?.kind === 'question'
        ? 'Переписка не записывает ответ без подтверждения.'
        : 'Эскиз можно обсудить до принятия предложения.'}
    </span>
  );
}
