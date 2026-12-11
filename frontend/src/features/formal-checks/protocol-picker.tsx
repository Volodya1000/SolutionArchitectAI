import {
  documentListOptions,
  documentVersionsOptions,
} from '../../shared/api/queries/document-queries';
import { useQuery } from '@tanstack/react-query';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { QueryStatus } from '../../shared/ui/feedback/query-status';
import type { EvidenceDraft } from './evidence-state';

export function ProtocolPicker({
  draft,
  update,
}: {
  draft: EvidenceDraft;
  update: (values: Partial<EvidenceDraft>) => void;
}) {
  const scope = useTaskScope();
  const documents = useQuery({
    ...documentListOptions(scope),
    retry: false,
  });
  const versions = useQuery({
    ...documentVersionsOptions(scope, draft.fileId || undefined),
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
      <QueryStatus
        query={documents}
        loading="Загружаем документы задачи…"
        failure="Не удалось загрузить документы задачи."
        retryLabel="Повторить загрузку документов"
      />
      <QueryStatus
        query={versions}
        loading="Загружаем версии протокола…"
        failure="Не удалось загрузить версии протокола."
        retryLabel="Повторить загрузку версий"
      />
    </section>
  );
}
