import { z } from 'zod';

export function memoryVersion(value: string | null): number | undefined {
  if (value === null || !/^[1-9]\d*$/.test(value)) return undefined;
  const version = Number(value);
  return Number.isSafeInteger(version) ? version : undefined;
}

export function memoryChat(value: string | null): string | undefined {
  const parsed = z.uuid().safeParse(value);
  return parsed.success ? parsed.data : undefined;
}

export function memoryAddress(id: string | undefined, version?: number, chatId?: string) {
  const query = new URLSearchParams();
  if (version !== undefined) query.set('version', String(version));
  if (chatId) query.set('chat', chatId);
  const suffix = query.size > 0 ? `?${query.toString()}` : '';
  return `/decisions${id ? `/${encodeURIComponent(id)}` : ''}${suffix}`;
}

export function memoryReturnQuery(id: string, version: number, chatId?: string) {
  const query = new URLSearchParams({ decision: id, decisionVersion: String(version) });
  if (chatId) query.set('chat', chatId);
  return query;
}
