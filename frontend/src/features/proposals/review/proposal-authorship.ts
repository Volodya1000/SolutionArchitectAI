import { z } from 'zod';
import { zProvenance } from '../../../shared/api/generated/zod.gen';
import type { ProposalView } from '../../../shared/api/resources/proposals';

const record = z.object({ provenance: zProvenance.partial({ author: true }) });

// Read the server's canonical delta. The request and model profile belong
// to the conversation and cannot identify who changed a particular row.
function provenance(after: string | null | undefined) {
  if (!after) return null;
  try {
    const value: unknown = JSON.parse(after);
    return record.safeParse(value).data?.provenance ?? null;
  } catch {
    return null;
  }
}

export function changeOrigin(after: string | null | undefined) {
  return provenance(after)?.kind ?? null;
}

export function reviewAuthor(p: ProposalView) {
  const origins = p.diff.map((row) => provenance(row.after));
  const manual = origins.find((origin) => origin?.kind === 'manual');
  if (manual) {
    const author = manual.author?.trim();
    if (author && origins.every((origin) => origin?.kind === 'manual' && origin.author === author))
      return 'Уточнил вручную · ' + author;
    return 'Содержит ручные уточнения';
  }
  if (origins.length && origins.every((origin) => origin?.kind === 'ai'))
    return p.parent_proposal_id ? 'ИИ · следующий вариант' : 'Предложение ИИ';
  if (p.status === 'already_accounted') return 'Объяснение ИИ';
  return null;
}
