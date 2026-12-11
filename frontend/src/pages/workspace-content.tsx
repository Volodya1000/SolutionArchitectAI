import { ArrowLeft, History } from 'lucide-react';
import { useOutletContext, useParams } from 'react-router';
import { Chat } from '../features/chat';
import { DecisionReturn } from '../features/decision-memory';
import { Documents } from '../features/documents';
import { TaskLink as Link } from '../shared/ui/task-link';
import { type ChatListQuery } from './chat-navigation';
import { chatTitle } from './chat-title';
import { DiscussionsPage } from './discussions-page';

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

export type WorkspaceChatContext = {
  chats: ChatListQuery;
  pending: boolean;
  create: (title?: string) => void;
  error: Error | null;
};

export function WorkspaceDocuments() {
  return (
    <>
      <DecisionReturn />
      <Documents />
    </>
  );
}

export function WorkspaceChat() {
  const { chatId } = useParams();
  const { chats, pending, create, error } = useOutletContext<WorkspaceChatContext>();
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
