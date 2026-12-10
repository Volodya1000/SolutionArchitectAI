import { ArrowLeft, History } from 'lucide-react';
import { TaskLink as Link } from '../shared/ui/task-link';
import { Chat } from '../features/chat';
import { Proposals } from '../features/proposals';
import { Documents } from '../features/documents';
import { TaskOverview } from '../features/overview';
import { Repository } from '../features/repository';
import { ModelWorkspace } from '../features/model';
import { Requirements } from '../features/requirements';
import { type ChatListQuery } from './chat-navigation';
import { DiscussionsPage } from './discussions-page';
import { DecisionMemoryPage, DecisionReturn } from '../features/decision-memory';
import { chatTitle } from './chat-title';

export type WorkspaceSection =
  | 'overview'
  | 'chat'
  | 'documents'
  | 'requirements'
  | 'repository'
  | 'questions'
  | 'proposals'
  | 'model'
  | 'decisions';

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
  create: (title?: string) => void;
  error: Error | null;
}) {
  if (section === 'repository') return <Repository />;

  if (section === 'decisions') return <DecisionMemoryPage />;

  if (section === 'proposals') return <Proposals />;
  if (section === 'overview') return <TaskOverview />;
  if (section === 'documents')
    return (
      <>
        <DecisionReturn />
        <Documents />
      </>
    );
  if (section === 'model') return <ModelWorkspace />;
  if (section === 'requirements') return <Requirements />;
  if (section === 'questions') return <Requirements questionsPage />;
  if (chatId)
    return (
      <>
        <DecisionReturn />
        <div className="conversation-navigation">
          <Link to="/chats">
            <ArrowLeft size={16} aria-hidden="true" />
            Все обсуждения
          </Link>
          <Link to="/chats?state=closed">
            <History size={16} aria-hidden="true" />
            История обсуждений
          </Link>
        </div>
        <Chat key={chatId} chatId={chatId} />
      </>
    );
  return <DiscussionsPage chats={chats} pending={pending} create={create} error={error} />;
}

export function WorkspaceHeading({
  section,
  title,
}: {
  section: WorkspaceSection;
  title: string | undefined;
}) {
  return section === 'chat' && title ? <h1 title={chatTitle(title)}>{chatTitle(title)}</h1> : null;
}
