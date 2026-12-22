import type { z } from 'zod';
import type { chatSchema, Snapshot } from './chat-contracts';

type Chat = z.infer<typeof chatSchema>;

export function mergeChatMetadata(current: Chat | undefined, incoming: Chat): Chat {
  if (!current) return incoming;
  return {
    ...incoming,
    discussion_kind: incoming.discussion_kind ?? current.discussion_kind ?? null,
    ...(current.title_revision > incoming.title_revision
      ? {
          title: current.title,
          title_state: current.title_state,
          title_revision: current.title_revision,
        }
      : {}),
    ...(current.state_revision > incoming.state_revision
      ? { state: current.state, state_revision: current.state_revision }
      : {}),
  };
}

export function reconcileChats(current: Chat[] | undefined, incoming: Chat[]): Chat[] {
  return incoming.map((chat) =>
    mergeChatMetadata(
      current?.find((saved) => saved.id === chat.id),
      chat,
    ),
  );
}

export function applyChatMetadata(
  snapshot: Snapshot | undefined,
  chat: Chat,
): Snapshot | undefined {
  return snapshot && snapshot.chat.id === chat.id
    ? { ...snapshot, chat: mergeChatMetadata(snapshot.chat, chat) }
    : snapshot;
}
