import { useState } from 'react';
import { z } from 'zod';
import type { CheckEvidenceSource, CheckSubject } from '../../shared/api/resources/formal-checks';
import { readStoredCommand, saveStoredCommand } from '../../shared/storage/stored-command';

const draftSchema = z.object({
  basis: z.string(),
  subjects: z.array(z.string()),
  sources: z.array(z.string()),
  versionId: z.string(),
  fileId: z.string(),
});
export type EvidenceDraft = z.infer<typeof draftSchema>;

export function useEvidenceDraft(key: string) {
  const [draft, setDraft] = useState<EvidenceDraft>(
    () =>
      readStoredCommand(key, draftSchema) ?? {
        basis: '',
        subjects: [],
        sources: [],
        versionId: '',
        fileId: '',
      },
  );
  const update = (values: Partial<EvidenceDraft>) => {
    const next = { ...draft, ...values };
    setDraft(next);
    saveStoredCommand(key, next);
  };
  return { draft, update };
}

export function selectedEvidence(
  draft: EvidenceDraft,
  subjects: CheckSubject[],
  sources: CheckEvidenceSource[],
) {
  return {
    subjects: subjects
      .filter((subject) => draft.subjects.includes(`${subject.kind}:${subject.id}`))
      .map(({ kind, id, revision }) => ({ kind, id, revision })),
    sources: sources.filter((source) => draft.sources.includes(source.pin.id)),
  };
}
