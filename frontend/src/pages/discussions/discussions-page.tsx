import { MessageSquare, Plus } from 'lucide-react';
import { useSearchParams } from 'react-router';
import { useEffect, useRef, useState } from 'react';
import { Button } from '../../shared/ui/button';
import { ChatNavigation, type ChatListQuery } from './chat-navigation';

export function DiscussionsPage({
  chats,
  pending,
  create,
  error,
}: {
  chats: ChatListQuery;
  pending: boolean;
  create: (title?: string) => void;
  error: Error | null;
}) {
  const [params, setParams] = useSearchParams();
  const [naming, setNaming] = useState(false);
  const closed = params.get('state') === 'closed';
  const state = closed ? 'closed' : 'open';
  const count = (value: 'open' | 'closed') =>
    chats.data?.filter((chat) => chat.state === value).length ?? 0;
  return (
    <section className="workspace-content discussions-page" aria-labelledby="discussions-title">
      <div className="discussions-heading">
        <div>
          <span className="eyebrow">ПЕРЕПИСКА ПО ЗАДАЧЕ</span>
          <h1 id="discussions-title">Обсуждения</h1>
          <p>Требования, решения и архитектура в отдельных темах с сохранённой историей.</p>
        </div>
        <div className="discussion-create-actions">
          <Button onClick={() => create()} disabled={pending}>
            <Plus size={17} aria-hidden="true" />
            Новый чат
          </Button>
          <Button
            variant="ghost"
            onClick={() => setNaming(true)}
            disabled={pending}
            aria-expanded={naming}
            aria-controls="new-topic-form"
          >
            Задать название
          </Button>
        </div>
      </div>
      {naming && <NewTopicForm pending={pending} create={create} cancel={() => setNaming(false)} />}
      {error && (
        <p role="alert" className="notice error-text">
          {error.message}
        </p>
      )}
      <div className="discussion-filters" role="group" aria-label="История обсуждений">
        <Button variant="ghost" aria-pressed={!closed} onClick={() => setParams({})}>
          Открытые ({count('open')})
        </Button>
        <Button
          variant="ghost"
          aria-pressed={closed}
          onClick={() => setParams({ state: 'closed' })}
        >
          Завершённые ({count('closed')})
        </Button>
      </div>
      {chats.isSuccess && count(state) === 0 && (
        <div className="empty-discussions">
          <MessageSquare size={28} aria-hidden="true" />
          <h2>{closed ? 'Завершённых тем пока нет' : 'Открытых обсуждений пока нет'}</h2>
          <p>
            {closed
              ? 'Здесь появятся завершённые темы. Их можно открыть и возобновить с той же перепиской и источниками.'
              : 'Начните новый чат или откройте завершённую тему из истории.'}
          </p>
        </div>
      )}
      <ChatNavigation chats={chats} chatId={undefined} state={state} />
    </section>
  );
}

function NewTopicForm({
  pending,
  create,
  cancel,
}: {
  pending: boolean;
  create: (title?: string) => void;
  cancel: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState('');
  useEffect(() => input.current?.focus(), []);
  return (
    <form
      id="new-topic-form"
      className="surface-card new-topic-form"
      onSubmit={(event) => {
        event.preventDefault();
        create(title.trim());
      }}
    >
      <h2>Обсуждение с названием</h2>
      <label htmlFor="topic-title">Название обсуждения</label>
      <input
        id="topic-title"
        ref={input}
        value={title}
        onChange={(event) => setTitle(event.target.value)}
        required
        maxLength={120}
        placeholder="Например, уточнить состав выгрузки"
      />
      <p className="notice">Тема сохранится в истории обсуждений этой задачи.</p>
      <div className="discussion-create-actions">
        <Button disabled={pending || !title.trim()}>Начать обсуждение</Button>
        <Button type="button" variant="ghost" onClick={cancel} disabled={pending}>
          Отмена
        </Button>
      </div>
    </form>
  );
}
