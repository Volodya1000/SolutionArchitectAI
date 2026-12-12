import { z } from 'zod';
import { sessionStore } from '../../storage/session-storage';

const positionSchema = z.object({
  id: z.string(),
  label: z.string(),
  top: z.number().nonnegative(),
  left: z.number().nonnegative(),
  contentTop: z.number().nonnegative(),
});
export type SourceReturnPosition = z.infer<typeof positionSchema>;
const storageKey = (address: string) => `source-return:${address}`;

export function readSourceReturn(address: string): SourceReturnPosition | null {
  try {
    const value: unknown = JSON.parse(sessionStore.get(storageKey(address)) ?? 'null');
    const parsed = positionSchema.safeParse(value);
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

export function saveSourceReturn(address: string, position: SourceReturnPosition) {
  sessionStore.set(storageKey(address), JSON.stringify(position));
}

export function registerReturnAddress(
  pathname: string,
  search: string,
  runId: string,
  requirementId: string,
): string {
  const query = new URLSearchParams(search);
  if (!query.has('category') && !query.has('requirement')) query.set('category', 'all');
  query.set('run', runId);
  query.set('requirement', requirementId);
  return `${pathname}?${query.toString()}`;
}

export function isRegisterReturn(address: string, registerPath: string): boolean {
  if (!address.startsWith('/')) return false;
  try {
    const target = new URL(address, window.location.origin);
    return target.origin === window.location.origin && target.pathname === registerPath;
  } catch {
    return false;
  }
}
