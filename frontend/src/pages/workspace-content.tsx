import { ArrowLeft, MessageSquare, Plus } from 'lucide-react';
import { TaskLink as Link } from '../shared/ui/task-link';
import { Chat } from '../features/chat';
import { Documents } from '../features/documents';
import { TaskOverview } from '../features/overview';
import { Repository } from '../features/repository';
import { Requirements } from '../features/requirements';
import { Button } from '../shared/ui/button';
import { ChatNavigation, type ChatListQuery } from './chat-navigation';

export type WorkspaceSection = 'overview' | 'chat' | 'documents' | 'requirements' | 'repository';

export function WorkspaceContent({
  section,
  chatId,
  chats,
  pending,
  create,
  error,
}: {
  section: WorkspaceSection;
  chatId: string | undefined;
  chats: ChatListQuery;
  pending: boolean;
  create: () => void;
  error: Error | null;
}) {
  if (section === 'repository') return <Repository />;
  if (section === 'overview') return <TaskOverview />;
  if (section === 'documents') return <Documents />;
  if (section === 'requirements') return <Requirements />;
  if (chatId)
    return (
      <>
        <div className="conversation-navigation">
          <Link to="/chats">
            <ArrowLeft size={16} aria-hidden="true" />
            Все обсуждения
          </Link>
        </div>
        <Chat key={chatId} chatId={chatId} />
      </>
    );
  return (
    <section className="workspace-content discussions-page" aria-labelledby="discussions-title">
      <div className="discussions-heading">
        <div>
          <h1 id="discussions-title">Обсуждения</h1>
          <p>Требования, решения и архитектура проекта в отдельных диалогах.</p>
        </div>
        <Button onClick={create} disabled={pending}>
          <Plus size={17} aria-hidden="true" />
          Новый чат
        </Button>
      </div>
      {error && (
        <p role="alert" className="notice error-text">
          {error.message}
        </p>
      )}
      {chats.data?.length === 0 && (
        <div className="empty-discussions">
          <MessageSquare size={28} aria-hidden="true" />
          <h2>Обсуждений пока нет</h2>
          <p>Начните новый чат, чтобы обсудить требования или архитектурное решение.</p>
        </div>
      )}
      <ChatNavigation chats={chats} chatId={undefined} />
    </section>
  );
}

export function WorkspaceHeading({
  section,
  title,
}: {
  section: WorkspaceSection;
  title: string | undefined;
}) {
  return section === 'chat' && title ? <h2>{title}</h2> : null;
}
