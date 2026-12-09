import { defaultTaskId, taskScopeKey } from '../../shared/api/task-address';
import { z } from 'zod';
import { sessionStore } from '../../shared/ui/session-storage';

const commandSchema = z.object({ command_id: z.uuid(), content: z.string() });
export type PendingCommand = z.infer<typeof commandSchema>;

export function readStoredCommand<T>(key: string, schema: z.ZodType<T>): T | null {
  try {
    const value: unknown = JSON.parse(sessionStore.get(key) ?? 'null');
    return schema.safeParse(value).data ?? null;
  } catch {
    return null;
  }
}

export function saveStoredCommand(key: string, command: object | null) {
  if (command) sessionStore.set(key, JSON.stringify(command));
  else sessionStore.remove(key);
}

export function readPending(chatId: string, taskId = defaultTaskId): PendingCommand | null {
  return readStoredCommand(scopedKey(taskId, `pending:${chatId}`), commandSchema);
}

export function savePending(
  chatId: string,
  command: PendingCommand | null,
  taskId = defaultTaskId,
) {
  saveStoredCommand(scopedKey(taskId, `pending:${chatId}`), command);
}

function scopedKey(taskId: string, key: string) {
  return taskId === defaultTaskId ? key : `${taskScopeKey(taskId).join(':')}:${key}`;
}
export const chatDraftKey = (taskId: string, chatId: string) =>
  scopedKey(taskId, `draft:${chatId}`);
