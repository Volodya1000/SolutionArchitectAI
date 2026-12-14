import { z } from 'zod';
import { zProvenance } from '../../../shared/api/generated/zod.gen';
import type { ProposalView } from '../../../shared/api/resources/proposals';

const record = z.object({ provenance: zProvenance });

// Read the server's canonical delta. The request and model profile belong
// to the conversation and cannot identify who changed a particular row.
export function changeOrigin(after: string | null | undefined) {
  if (!after) return null;
  try {
    const value: unknown = JSON.parse(after);
    return record.safeParse(value).data?.provenance.kind ?? null;
  } catch {
    return null;
  }
}

export function reviewAuthor(p: ProposalView) {
  const decision = p.diff.find((d) => d.path.startsWith('decisions/'));
  const kind = changeOrigin(decision?.after);
  if (p.diff.some((row) => changeOrigin(row.after) === 'manual'))
    return 'Уточнил вручную · ' + p.author_name;
  if (kind === 'ai') return p.parent_proposal_id ? 'ИИ · следующий вариант' : 'Предложение ИИ';
  if (p.status === 'already_accounted') return 'Объяснение ИИ';
  return 'Запрос · ' + p.author_name;
}
