import { useCallback, useMemo, useSyncExternalStore } from 'react';
import type { z } from 'zod';
import { commandStore, type StoredCommand } from '../storage/command-store';
import { sessionStore } from '../storage/session-storage';

export function useStoredCommand<C extends StoredCommand>(key: string, schema: z.ZodType<C>) {
  const store = useMemo(() => commandStore(key, schema), [key, schema]);
  const snapshot = useCallback(() => sessionStore.get(key), [key]);
  const raw = useSyncExternalStore(sessionStore.subscribe, snapshot, () => null);
  const pending = useMemo(() => {
    if (!raw) return null;
    try {
      const value: unknown = JSON.parse(raw);
      return schema.safeParse(value).data ?? null;
    } catch {
      return null;
    }
  }, [raw, schema]);
  return { pending, store };
}
