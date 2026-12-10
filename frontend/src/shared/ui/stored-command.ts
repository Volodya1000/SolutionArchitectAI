import { z } from 'zod';
import { sessionStore } from './session-storage';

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
