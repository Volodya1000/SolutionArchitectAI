import { documentListOptions } from '../../shared/api/queries/document-queries';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { AnalysisForm } from './analysis/analysis-form';
import { DocumentCard } from './document-card';
import { useSavedWork } from './saved-work';
import type { Document } from '../../shared/api/resources/documents';
import { UploadForm } from './upload/upload-form';
import { VersionViewer } from './versions/version-viewer';

function UploadDestination({ documents }: { documents: Document[] }) {
  const [destination, setDestination] = useState('');
  const target = documents.find((d) => d.file_id === destination);
  return (
    <>
      {documents.length > 0 && (
        <label className="upload-destination">
          Куда загрузить файл
          <select
            value={target?.file_id ?? ''}
            onChange={(event) => setDestination(event.target.value)}
          >
            <option value="">Новый документ</option>
            {documents.map((document) => (
              <option key={document.file_id} value={document.file_id}>
                Новая версия · {document.name}
              </option>
            ))}
          </select>
          <small>
            {target
              ? 'История сохранится. Сравните версии в карточке документа.'
              : 'Если вы обновляете BRD, выберите его название в списке.'}
          </small>
        </label>
      )}
      {target ? (
        <UploadForm key={target.file_id} fileId={target.file_id} name={target.name} />
      ) : (
        <UploadForm key="new" />
      )}
    </>
  );
}
export function Documents() {
  const { analysisDraft } = useSavedWork();
  const scope = useTaskScope();
  const [search] = useSearchParams();
  const [draft, setDraft] = useState(analysisDraft.read);
  const selected: ReadonlySet<string> = new Set(draft.versionIds);
  const versionId = search.get('version');
  const documents = useQuery({
    ...documentListOptions(scope),
    enabled: !versionId,
  });
  function toggle(id: string) {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    updateDraft({ ...draft, versionIds: [...next] });
  }
  function updateDraft(next: typeof draft) {
    analysisDraft.save(next);
    setDraft(next);
  }
  function selectVersion(ids: string[], id: string) {
    const versions = new Set(ids);
    updateDraft({
      ...draft,
      versionIds: [...draft.versionIds.filter((v) => !versions.has(v)), id],
    });
  }
  if (versionId) {
    const listAddress = new URLSearchParams(search);
    listAddress.delete('version');
    listAddress.delete('fragment');
    listAddress.delete('addendum');
    return (
      <div className="workspace-content">
        <div className="page-intro">
          <h1>Источник BRD</h1>
          <TaskLink className="text-link" to={`/documents?${listAddress.toString()}`}>
            Все документы
          </TaskLink>
        </div>
        <VersionViewer key={versionId} versionId={versionId} fragmentId={search.get('fragment')} />
      </div>
    );
  }
  return (
    <div className="workspace-content">
      <div className="page-intro">
        <h1>Документы</h1>
        <p>Загрузите BRD, чтобы получить быстрый эскиз или извлечь требования.</p>
      </div>
      <section className="surface-card document-card" aria-label="Загрузка документа">
        <UploadDestination documents={documents.data ?? []} />
        <p className="notice">Доступные расширения: .txt, .md, .markdown, .pdf, .docx.</p>
      </section>
      {documents.isPending && <p role="status">Загружаем документы…</p>}
      {documents.isError && (
        <QueryError
          error={documents.error}
          retry={() => {
            void documents.refetch();
          }}
        />
      )}
      {documents.data?.length === 0 && (
        <p className="notice">Документов пока нет. Загрузите исходный BRD для анализа.</p>
      )}
      <div className="document-list">
        {documents.data?.map((document) => (
          <DocumentCard
            key={document.file_id + String(search.get('compare') === document.file_id)}
            compare={search.get('compare') === document.file_id}
            document={document}
            selected={selected}
            toggle={toggle}
            selectVersion={selectVersion}
          />
        ))}
      </div>
      <AnalysisForm
        selected={selected}
        scope={draft.scope}
        setScope={(scope) => updateDraft({ ...draft, scope })}
      />
    </div>
  );
}
