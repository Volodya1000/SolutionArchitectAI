import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { useDocumentApi } from '../../shared/api/documents';
import { useTaskScope } from '../../shared/api/task-context';
import { QueryError } from '../../shared/ui/query-error';
import { TaskLink } from '../../shared/ui/task-link';
import { AnalysisForm } from './analysis/analysis-form';
import { DocumentCard } from './document-card';
import { useSavedWork } from './saved-work';
import { UploadForm } from './upload/upload-form';
import { VersionViewer } from './versions/version-viewer';

export function Documents() {
  const { analysisDraft } = useSavedWork();
  const { key: scopeKey } = useTaskScope();
  const { documentList } = useDocumentApi();
  const [search] = useSearchParams();
  const [draft, setDraft] = useState(analysisDraft.read);
  const selected: ReadonlySet<string> = new Set(draft.versionIds);
  const versionId = search.get('version');
  const documents = useQuery({
    queryKey: [...scopeKey, 'documents'],
    queryFn: documentList,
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
        {!versionId && <span className="eyebrow">ИСТОЧНИКИ ТРЕБОВАНИЙ</span>}
        <h1>{versionId ? 'Источник BRD' : 'Документы'}</h1>
        {!versionId && <p>Загрузите исходные требования или откройте сохранённую версию.</p>}
      </div>
      <section className="surface-card document-card" aria-label="Загрузка документа">
        <UploadForm />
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
            key={document.file_id}
            document={document}
            selected={selected}
            toggle={toggle}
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
