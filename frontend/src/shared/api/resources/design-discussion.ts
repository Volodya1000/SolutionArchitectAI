import { z } from 'zod';
import { chatSchema, snapshotSchema } from '../contracts/chat-contracts';
import type { TaskScope } from '../scope/task-context';

type Discussion = z.infer<typeof chatSchema>;

function eligible(chat: Discussion, taskId: string, title: string) {
  return (
    chat.task_id === taskId &&
    chat.title === title &&
    chat.state === 'open' &&
    !chat.pinned &&
    !chat.discussion_kind
  );
}

async function findOrCreate(scope: TaskScope, title: string) {
  const chats = await scope.request('/chats', z.array(chatSchema));
  const candidate = chats.find((chat) => eligible(chat, scope.taskId, title));
  if (candidate) {
    // The list has no messages. Verify the latest candidate before selecting it.
    const result = await scope.request('/chats/' + candidate.id, snapshotSchema);
    if (
      result.chat.id === candidate.id &&
      eligible(result.chat, scope.taskId, title) &&
      result.messages.length === 0 &&
      result.runs.length === 0
    )
      return result.chat;
  }
  return scope.request('/chats', chatSchema, { method: 'POST', body: JSON.stringify({ title }) });
}

export function openDesignDiscussion(scope: TaskScope, title: string) {
  if (!navigator.locks) return findOrCreate(scope, title);
  return navigator.locks.request('design-discussion:' + scope.taskId, () =>
    findOrCreate(scope, title),
  );
}

export function discussionLabel(chat: Discussion, options: readonly Discussion[]) {
  const duplicates = options.filter((item) => item.state === 'open' && item.title === chat.title);
  if (duplicates.length < 2) return chat.title;
  const index = duplicates.findIndex((item) => item.id === chat.id);
  return (
    chat.title +
    ' · ' +
    new Date(chat.created_at).toLocaleString('ru-RU') +
    ' · №' +
    String(index + 1)
  );
}
