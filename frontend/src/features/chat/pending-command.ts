import { z } from 'zod';
import { defaultTaskId, taskScopeKey } from '../../shared/api/scope/task-address';
import { readStoredCommand, saveStoredCommand } from '../../shared/storage/stored-command';
export { readStoredCommand, saveStoredCommand } from '../../shared/storage/stored-command';

const commandSchema = z.object({ command_id: z.uuid(), content: z.string() });
export type PendingCommand = z.infer<typeof commandSchema>;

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
