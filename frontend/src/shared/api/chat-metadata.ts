import type { z } from 'zod';
import type { chatSchema, Snapshot } from './client';

type Chat = z.infer<typeof chatSchema>;

export function mergeChatMetadata(current: Chat | undefined, incoming: Chat): Chat {
  return current && current.title_revision > incoming.title_revision
    ? {
        ...incoming,
        title: current.title,
        title_state: current.title_state,
        title_revision: current.title_revision,
      }
    : incoming;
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
