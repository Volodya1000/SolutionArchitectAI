import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { z } from 'zod';
import { ApiError } from '../../shared/api/api-error';
import { type Snapshot } from '../../shared/api/client';
import { zChangeDiscussionState, zDiscussionStateView } from '../../shared/api/generated/zod.gen';
import { useTaskScope } from '../../shared/api/task-context';
import { mergeChatMetadata } from '../../shared/api/chat-metadata';
import { Button } from '../../shared/ui/button';
import { readStoredCommand, saveStoredCommand } from './pending-command';

type Command = z.infer<typeof zChangeDiscussionState>;
type Chat = Snapshot['chat'];

export function DiscussionLifecycle({ chat, running }: { chat: Chat; running: boolean }) {
  const scope = useTaskScope();
  const client = useQueryClient();
  const storageKey = `${scope.key.join(':')}:discussion-state:${chat.id}`;
  const [pending, setPending] = useState(() =>
    readStoredCommand(storageKey, zChangeDiscussionState),
  );
  const savePending = (command: Command | null) => {
    saveStoredCommand(storageKey, command);
    setPending(command);
  };
  const change = useMutation({
    mutationFn: (command: Command) => {
      savePending(command);
      return scope.request(`/chats/${chat.id}/state`, zDiscussionStateView, {
        method: 'POST',
        body: JSON.stringify(command),
      });
    },
    onSuccess: (result) => {
      const apply = (saved: Chat) =>
        mergeChatMetadata(saved, {
          ...saved,
          state: result.state,
          state_revision: result.state_revision,
        });
      client.setQueryData<Snapshot>([...scope.key, 'chat', chat.id], (saved) =>
        saved ? { ...saved, chat: apply(saved.chat) } : saved,
      );
      client.setQueryData<Chat[]>([...scope.key, 'chats'], (saved) =>
        saved?.map((item) => (item.id === chat.id ? apply(item) : item)),
      );
      savePending(null);
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status < 500) savePending(null);
    },
    onSettled: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: [...scope.key, 'chat', chat.id] }),
        client.invalidateQueries({ queryKey: [...scope.key, 'chats'] }),
      ]);
    },
  });
  const closed = chat.state === 'closed';
  return (
    <section className="discussion-lifecycle" aria-label="Состояние темы">
      <div>
        <strong>{closed ? 'Тема завершена' : 'Открытая тема'}</strong>
        <p>
          {closed
            ? 'Переписка и источники сохранены. Возобновите тему, чтобы продолжить.'
            : 'История и предмет сохранятся после завершения.'}
        </p>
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
        <p role="status">
          Результат команды не подтверждён. Повтор безопасен и использует тот же идентификатор.
        </p>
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
