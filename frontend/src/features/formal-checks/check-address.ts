import type { DiagramSource } from '../../shared/api/resources/diagrams';
import { zDiagramSourceOutput } from '../../shared/api/generated/zod.gen';

export function decodeCheckSource(value: string | null): DiagramSource | undefined {
  if (!value) return undefined;
  try {
    const result = zDiagramSourceOutput.safeParse(JSON.parse(value));
    return result.success ? result.data : undefined;
  } catch {
    return undefined;
  }
}
