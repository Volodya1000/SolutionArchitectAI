import { useMemo } from 'react';
import { z } from 'zod';
import { scopeKey } from '../../shared/api/scope/task-address';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { commandStore } from '../../shared/storage/command-store';
import { sessionStore } from '../../shared/storage/session-storage';
import { readStoredCommand } from '../../shared/storage/stored-command';

const draftSchema = z.object({ versionIds: z.array(z.string()), scope: z.string() });
export const extractionCommandSchema = z.object({
  operation_id: z.uuid(),
  version_ids: z.array(z.string()),
  analysis_scope: z.string(),
  answer_history_mode: z.enum(['reuse', 'new']).optional(),
  answer_history_id: z.string().nullable().optional(),
});
const uploadDescriptionSchema = z.object({
  operationId: z.uuid(),
  fileId: z.string().nullable(),
  name: z.string(),
  size: z.number(),
  sha256: z.string(),
});
export type UploadDescription = z.infer<typeof uploadDescriptionSchema>;

export async function describeUpload(
  file: File,
  fileId: string | null,
): Promise<UploadDescription> {
  const bytes = await new Promise<ArrayBuffer>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () =>
      reader.result instanceof ArrayBuffer
        ? resolve(reader.result)
        : reject(new Error('Не удалось прочитать файл.'));
    reader.onerror = () => reject(new Error('Не удалось прочитать файл.'));
    reader.readAsArrayBuffer(file);
  });
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  const sha256 = [...new Uint8Array(hash)]
    .map((byte) => byte.toString(16).padStart(2, '0'))
    .join('');
  return { fileId, operationId: crypto.randomUUID(), name: file.name, size: file.size, sha256 };
}

export function sameUpload(left: UploadDescription, right: UploadDescription): boolean {
  return (
    left.fileId === right.fileId &&
    left.name === right.name &&
    left.size === right.size &&
    left.sha256 === right.sha256
  );
}

function createSavedWork(scopeKey: readonly unknown[]) {
  const prefix = `${scopeKey.join(':')}:documents`;
  const analysisDraft = {
    snapshot: () => sessionStore.get(`${prefix}:draft`),
    read: () => readStoredCommand(`${prefix}:draft`, draftSchema) ?? { versionIds: [], scope: '' },
    save: (draft: z.infer<typeof draftSchema>) =>
      sessionStore.set(`${prefix}:draft`, JSON.stringify(draft)),
  };
  const extractionCommand = commandStore(`${prefix}:analysis`, extractionCommandSchema);
  const uploadDescription = {
    read: (fileId: string | null) =>
      readStoredCommand(`${prefix}:upload:${fileId ?? 'new'}`, uploadDescriptionSchema),
    save: (command: UploadDescription) =>
      sessionStore.set(`${prefix}:upload:${command.fileId ?? 'new'}`, JSON.stringify(command)),
    clear: (command: UploadDescription) => {
      if (uploadDescription.read(command.fileId)?.operationId === command.operationId)
        sessionStore.remove(`${prefix}:upload:${command.fileId ?? 'new'}`);
    },
  };

  return { analysisDraft, extractionCommand, uploadDescription };
}
export const { analysisDraft, extractionCommand, uploadDescription } = createSavedWork(scopeKey);
export function useSavedWork() {
  const { key } = useTaskScope();
  return useMemo(() => createSavedWork(key), [key]);
}
