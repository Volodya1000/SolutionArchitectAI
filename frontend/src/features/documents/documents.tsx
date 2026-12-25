import { documentListOptions } from '../../shared/api/queries/document-queries';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { AnalysisForm } from './analysis/analysis-form';
import { DocumentLibrary } from './document-library';
import { useDocumentSelection } from './use-document-selection';
import { VersionViewer } from './versions/version-viewer';

export function Documents() {
  const scope = useTaskScope();
  const [search] = useSearchParams();
  const versionId = search.get('version');
  const documents = useQuery({
    ...documentListOptions(scope),
    enabled: !versionId,
  });
  const selection = useDocumentSelection(documents.isSuccess ? documents.data : undefined);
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
      {documents.isPending && <p role="status">Загружаем документы…</p>}
      {documents.isError && (
        <QueryError
          error={documents.error}
          retry={() => {
            void documents.refetch();
          }}
        />
      )}
      <DocumentLibrary
        documents={documents.data}
        compareId={search.get('compare')}
        selection={selection}
      />
      <AnalysisForm
        selected={selection.selected}
        scope={selection.scope}
        setScope={selection.setScope}
      />
    </div>
  );
}
