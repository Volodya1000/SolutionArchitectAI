import type { z } from 'zod';
import { readStoredCommand, saveStoredCommand } from './stored-command';

export type StoredCommand =
  | { operation_id: string }
  | { command: { operation_id: string } }
  | { body: { operation_id: string } };

export function commandId(command: StoredCommand): string {
  if ('operation_id' in command) return command.operation_id;
  if ('command' in command) return command.command.operation_id;
  return command.body.operation_id;
}

export function commandStore<C extends StoredCommand>(key: string, schema: z.ZodType<C>) {
  return {
    key,
    read: () => readStoredCommand(key, schema),
    save: (command: C) => saveStoredCommand(key, command),
    clear(operationId: string): boolean {
      const current = readStoredCommand(key, schema);
      if (!current || commandId(current) !== operationId) return false;
      saveStoredCommand(key, null);
      return true;
    },
  };
}
