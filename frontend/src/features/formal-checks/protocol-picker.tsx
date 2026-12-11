import { taskKeys } from '../../shared/api/queries/query-keys';
import { useQuery } from '@tanstack/react-query';
import { useDocumentApi } from '../../shared/api/resources/documents';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/feedback/query-error';
import type { EvidenceDraft } from './evidence-state';

export function ProtocolPicker({
  draft,
  update,
}: {
  draft: EvidenceDraft;
  update: (values: Partial<EvidenceDraft>) => void;
}) {
  const scope = useTaskScope();
  const { documentList, documentVersions } = useDocumentApi();
  const documents = useQuery({
    queryKey: taskKeys(scope.key).documents(),
    queryFn: documentList,
    retry: false,
  });
  const versions = useQuery({
    queryKey: taskKeys(scope.key).documentVersions(draft.fileId),
    queryFn: () => documentVersions(draft.fileId),
    enabled: draft.fileId !== '',
    retry: false,
  });
  return (
    <section aria-label="Протокол проверки допущения">
      <h3>Загруженный протокол</h3>
      <p className="formal-muted">
        Выберите неизменяемую версию документа и конкретную цитату. При необходимости сначала
        загрузите протокол в документы этой задачи.
      </p>
      <div className="formal-actions">
        <a href={scope.href('/documents')} target="_blank" rel="noreferrer">
          Открыть документы задачи
        </a>
        <Button variant="outline" onClick={() => void documents.refetch()}>
          Обновить список документов
        </Button>
      </div>
      <label>
        Документ с основанием
        <select
          value={draft.fileId}
          onChange={(event) => update({ fileId: event.target.value, versionId: '', sources: [] })}
        >
          <option value="">Выберите документ</option>
          {documents.data?.map((document) => (
            <option value={document.file_id} key={document.file_id}>
              {document.name}
            </option>
          ))}
        </select>
      </label>
      {draft.fileId && (
        <label>
          Версия протокола
          <select
            value={draft.versionId}
            onChange={(event) => update({ versionId: event.target.value, sources: [] })}
          >
            <option value="">Выберите версию</option>
            {versions.data?.map((version, index) => (
              <option key={version.version_id} value={version.version_id}>
                {version.original_name} · версия {versions.data.length - index} ·{' '}
                {new Date(version.uploaded_at).toLocaleString('ru-RU')}
              </option>
            ))}
          </select>
        </label>
      )}
      {documents.isError && (
        <QueryError error={documents.error} retry={() => void documents.refetch()} />
      )}
      {versions.isError && (
        <QueryError error={versions.error} retry={() => void versions.refetch()} />
      )}
    </section>
  );
}
