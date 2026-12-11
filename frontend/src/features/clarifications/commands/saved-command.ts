import { z } from 'zod';
import { scopeKey } from '../../../shared/api/scope/task-address';
import { sessionStore } from '../../../shared/storage/session-storage';
import { readStoredCommand } from '../../../shared/storage/stored-command';

export function savedValue<T>(
  key: string,
  schema: z.ZodType<T>,
  keyScope: readonly unknown[] = scopeKey,
) {
  const storageKey = `${keyScope.join(':')}:clarifications:${key}`;
  return {
    read(): T | null {
      return readStoredCommand(storageKey, schema);
    },
    save(value: T) {
      sessionStore.set(storageKey, JSON.stringify(value));
    },
    clear() {
      sessionStore.remove(storageKey);
    },
  };
}
