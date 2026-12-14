import type { ChatListQuery } from '../discussions/chat-navigation';
export type WorkspaceSection =
  | 'settings'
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
