import { lazy } from 'react';
import { ArrowLeft, History } from 'lucide-react';
import { useOutletContext, useParams } from 'react-router';
import { DecisionReturn } from '../../features/decision-memory';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import { DiscussionsPage } from '../discussions/discussions-page';
import type { WorkspaceChatContext } from './workspace-types';

const Chat = lazy(() => import('../../features/chat').then((module) => ({ default: module.Chat })));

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
