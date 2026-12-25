import { z } from 'zod';
import {
  zArchitectureObjectInput,
  zProvenance,
  zRelationshipInput,
} from '../../../shared/api/generated/zod.gen';
import type { ProposalView } from '../../../shared/api/resources/proposals';

const record = z.object({ provenance: zProvenance.partial({ author: true }) });

// Read the server's canonical delta. The request and model profile belong
// to the conversation and cannot identify who changed a particular row.
function parseRecord(text: string | null | undefined): unknown {
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function provenance(after: string | null | undefined) {
  return record.safeParse(parseRecord(after)).data?.provenance ?? null;
}

// Different calls can use separate owned interfaces with identical method names.
// Resolve the original interface by ID before comparing human-readable directions.
export function manualConnections(diff: ProposalView['diff']) {
  const objects = new Map<string, z.infer<typeof zArchitectureObjectInput>>();
  const calls: z.infer<typeof zRelationshipInput>[] = [];
  for (const row of diff) {
    if (row.path.startsWith('objects/')) {
      const object = zArchitectureObjectInput.safeParse(parseRecord(row.before)).data;
      if (object) objects.set(object.id, object);
    } else if (row.path.startsWith('relationships/')) {
      const call = zRelationshipInput.safeParse(parseRecord(row.before)).data;
      if (call?.kind === 'interaction') calls.push(call);
    }
  }
  return calls.flatMap((call) => {
    const contract = objects.get(call.semantics?.interface_id ?? '');
    if (call.provenance.kind !== 'manual' && contract?.provenance.kind !== 'manual') return [];
    return [
      {
        source: objects.get(call.source_id)?.name,
        target: objects.get(call.target_id)?.name,
        name: call.name,
      },
    ];
  });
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
      return { manualAuthor: author };
    return 'Содержит ручные уточнения';
  }
  if (origins.length && origins.every((origin) => origin?.kind === 'ai'))
    return p.parent_proposal_id ? 'ИИ · следующий вариант' : 'Предложение ИИ';
  if (p.status === 'already_accounted') return 'Объяснение ИИ';
  return null;
}
