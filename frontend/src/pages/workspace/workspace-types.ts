import type { ChatListQuery } from '../discussions/chat-navigation';
export type WorkspaceSection =
  | 'overview'
  | 'chat'
  | 'documents'
  | 'requirements'
  | 'repository'
  | 'questions'
  | 'proposals'
  | 'model'
  | 'checks'
  | 'decisions';

export type WorkspaceChatContext = {
  chats: ChatListQuery;
  pending: boolean;
  create: (title?: string) => void;
  error: Error | null;
};
