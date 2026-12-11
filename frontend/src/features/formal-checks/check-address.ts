import type { DiagramSource } from '../../shared/api/resources/diagrams';
import { zDiagramSourceOutput } from '../../shared/api/generated/zod.gen';

export function formalCheckAddress(
  source: DiagramSource,
  runId?: string,
  checkId?: string,
): string {
  const query = new URLSearchParams({ snapshot: JSON.stringify(source) });
  if (runId) query.set('run', runId);
  if (checkId) query.set('check', checkId);
  return `/checks?${query.toString()}`;
}

export function decodeCheckSource(value: string | null): DiagramSource | undefined {
  if (!value) return undefined;
  try {
    const result = zDiagramSourceOutput.safeParse(JSON.parse(value));
    return result.success ? result.data : undefined;
  } catch {
    return undefined;
  }
}
