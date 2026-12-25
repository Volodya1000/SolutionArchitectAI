import { useMutation, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { MessageSquare, MoreHorizontal, Pin } from 'lucide-react';
import { useRef, useState } from 'react';
import { z } from 'zod';
import { chatSchema } from '../../shared/api/contracts/chat-contracts';
import { mergeChatMetadata } from '../../shared/api/contracts/chat-metadata';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import { chatTitle } from './chat-title';

const kinds = {
  question: 'Вопрос',
  requirement: 'Требование',
  assumption: 'Допущение',
  source: 'Источник',
  decision: 'Решение',
  model_data: 'Модель',
};
type Chat = z.infer<typeof chatSchema>;
export type ChatListQuery = UseQueryResult<Chat[], Error>;

export function ChatNavigation({
  chats,
  chatId,
  state = 'open',
}: {
  chats: ChatListQuery;
  chatId: string | undefined;
  state?: Chat['state'];
}) {
  return (
    <nav aria-label="Чаты" className="chat-list">
      {chats.data
        ?.filter((chat) => chat.state === state)
        .map((chat) => (
          <ChatItem key={chat.id} chat={chat} selected={chat.id === chatId} />
        ))}
      {chats.isPending && <p role="status">Загружаем чаты…</p>}
      {chats.isError && (
        <p role="alert">
          Не удалось загрузить чаты.
          <Button
            variant="ghost"
            onClick={() => {
              void chats.refetch();
            }}
          >
            Повторить
          </Button>
        </p>
      )}
    </nav>
  );
}

function ChatItem({ chat, selected }: { chat: Chat; selected: boolean }) {
  const label = chatTitle(chat.title);
  const { key: scopeKey, request } = useTaskScope();
  const client = useQueryClient();
  const [title, setTitle] = useState(chat.title);
  const actions = useRef<HTMLDetailsElement>(null);
  const save = useMutation({
    mutationFn: (update: { title: string } | { pinned: boolean }) =>
      request(`/chats/${chat.id}`, chatSchema, {
        method: 'PATCH',
        body: JSON.stringify(update),
      }),
    onSuccess: async (chat) => {
      client.setQueryData<Chat[]>(taskKeys(scopeKey).chats(), (current) =>
        current?.map((saved) => (saved.id === chat.id ? mergeChatMetadata(saved, chat) : saved)),
      );
      await client.invalidateQueries({ queryKey: taskKeys(scopeKey).chats() });
    },
  });
  return (
    <div className="chat-item">
      <div className="chat-item-heading">
        <Link
          to={`/chats/${chat.id}`}
          aria-current={selected ? 'page' : undefined}
          className="chat-link"
          title={label}
        >
          {chat.pinned ? (
            <Pin size={16} aria-hidden="true" />
          ) : (
            <MessageSquare size={16} aria-hidden="true" />
          )}
          <span>
            {chat.discussion_kind && (
              <small className="topic-badge">{kinds[chat.discussion_kind]}</small>
            )}
            {label}
          </span>
          {chat.pinned && <span className="sr-only"> (закреплён)</span>}
        </Link>
        <details ref={actions} className="chat-actions" aria-label={`Настройки чата: ${label}`}>
          <summary
            aria-label={`Действия чата: ${label}`}
            onClick={() => {
              if (!actions.current?.open) setTitle(chat.title);
            }}
          >
            <MoreHorizontal size={18} aria-hidden="true" />
          </summary>
          <div className="chat-action-panel">
            <form
              onSubmit={(event) => {
                event.preventDefault();
                save.mutate({ title: title.trim() });
              }}
            >
              <label>
                Название чата
                <input
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  maxLength={120}
                  required
                />
              </label>
              <Button variant="outline" disabled={save.isPending || !title.trim()}>
                Сохранить название
              </Button>
            </form>
            <Button
              variant="ghost"
              disabled={save.isPending}
              onClick={() => save.mutate({ pinned: !chat.pinned })}
            >
              {chat.pinned ? 'Открепить чат' : 'Закрепить чат'}
            </Button>
            {save.isError && <p role="alert">Не удалось сохранить. Повторите действие.</p>}
            {save.isSuccess && <p role="status">Сохранено</p>}
          </div>
        </details>
      </div>
      <p className="chat-item-meta">
        {chat.last_question ? (
          <>
            <time dateTime={chat.last_question.asked_at}>
              Последний вопрос ·{' '}
              {new Date(chat.last_question.asked_at).toLocaleString('ru-RU', {
                dateStyle: 'short',
                timeStyle: 'short',
              })}
            </time>
            <span className="chat-question-preview">{chat.last_question.text}</span>
          </>
        ) : (
          <time dateTime={chat.created_at}>
            Создана {new Date(chat.created_at).toLocaleDateString('ru-RU')}
          </time>
        )}
      </p>
    </div>
  );
}
