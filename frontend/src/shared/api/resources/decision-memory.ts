import { z } from 'zod';
import { request } from '../transport/client';
import { zDecisionMemoryView, zDecisionMemoryDetail } from '../generated/zod.gen';

export type DecisionMemory = z.infer<typeof zDecisionMemoryView>;
export type DecisionDetail = z.infer<typeof zDecisionMemoryDetail>;
export type MemoryEntry = DecisionMemory['decisions'][number];

function memoryRoot(taskId: string, decisionId?: string) {
  const root = `/tasks/${encodeURIComponent(taskId)}/decision-memory`;
  return decisionId ? `${root}/${encodeURIComponent(decisionId)}` : root;
}

export async function readDecisionMemory(taskId: string, version?: number) {
  const suffix = version === undefined ? '' : `?version=${String(version)}`;
  const result = await request(`${memoryRoot(taskId)}${suffix}`, zDecisionMemoryView);
  if (result.task_id !== taskId || (version !== undefined && result.version !== version))
    throw new Error('Память относится к другой задаче или редакции.');
  return result;
}

export async function readDecision(taskId: string, decisionId: string, version?: number) {
  const suffix = version === undefined ? '' : `?version=${String(version)}`;
  const result = await request(`${memoryRoot(taskId, decisionId)}${suffix}`, zDecisionMemoryDetail);
  if (result.task_id !== taskId || (version !== undefined && result.version !== version))
    throw new Error('Решение относится к другой задаче или редакции.');
  if (result.entry.decision.id !== decisionId) throw new Error('Получено другое решение.');
  return result;
}
