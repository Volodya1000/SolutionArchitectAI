import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useState } from 'react';
import { ApiError } from '../../../shared/api/errors/api-error';
import { useDocumentApi } from '../../../shared/api/resources/documents';
import { taskKeys } from '../../../shared/api/queries/query-keys';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { describeUpload, sameUpload, useSavedWork, type UploadDescription } from '../saved-work';

type SelectedUpload = { file: File; description: UploadDescription };

export function useUpload(fileId: string | null) {
  const { uploadDescription } = useSavedWork();
  const { key: scopeKey } = useTaskScope();
  const { readUploadOperation, uploadDocument } = useDocumentApi();
  const client = useQueryClient();
  const [saved, setSaved] = useState(() => uploadDescription.read(fileId));
  const [selected, setSelected] = useState<SelectedUpload | null>(null);
  const refresh = useCallback(
    () =>
      Promise.all([
        client.invalidateQueries({ queryKey: taskKeys(scopeKey).documents() }),
        client.invalidateQueries({ queryKey: taskKeys(scopeKey).overview() }),
      ]),
    [client, scopeKey],
  );
  const recovery = useQuery({
    queryKey: [...scopeKey, 'upload-operation', saved?.operationId],
    enabled: saved !== null,
    retry: false,
    queryFn: () => (saved ? readUploadOperation(saved.operationId) : Promise.resolve(null)),
  });
  useEffect(() => {
    if (recovery.data?.stage !== 'completed' || !saved) return;
    if (uploadDescription.read(fileId)?.operationId !== saved.operationId) return;
    uploadDescription.clear(saved);
    void refresh();
  }, [recovery.data, saved, uploadDescription, fileId, refresh]);
  const completed = recovery.data?.stage === 'completed';
  const selection = useMutation({
    mutationFn: async (file: File) => {
      const description = await describeUpload(file, fileId);
      if (saved && !completed) {
        if (!sameUpload(saved, description))
          throw new Error(
            'Выберите тот же файл: имя, размер и содержимое должны совпадать с незавершённой загрузкой.',
          );
        return { file, description: saved };
      }
      return { file, description };
    },
    onSuccess: setSelected,
  });
  const upload = useMutation({
    mutationFn: async ({ file, description }: SelectedUpload) => {
      const pending = uploadDescription.read(fileId);
      if (pending) {
        const operation = await readUploadOperation(pending.operationId);
        if (operation?.stage === 'completed') return operation.version;
      }
      uploadDescription.save(description);
      setSaved(description);
      try {
        return await uploadDocument({ file, fileId, operationId: description.operationId });
      } catch (error) {
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
          uploadDescription.clear(description);
          setSaved(null);
        }
        throw error;
      }
    },
    onSuccess: async (_version, command) => {
      uploadDescription.clear(command.description);
      setSaved(null);
      setSelected(null);
      await refresh();
    },
  });
  function select(file: File | undefined) {
    setSelected(null);
    upload.reset();
    selection.reset();
    if (file) selection.mutate(file);
  }
  const checking = selection.isPending || (saved !== null && recovery.isPending);
  const error = selection.error ?? upload.error;
  return { saved, selected, selection, recovery, completed, upload, select, checking, error };
}
