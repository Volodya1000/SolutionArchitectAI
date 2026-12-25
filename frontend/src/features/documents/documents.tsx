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
  const [search] = useSearchParams();
  const versionId = search.get('version');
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
  return <DocumentList compareId={search.get('compare')} />;
}

function DocumentList({ compareId }: { compareId: string | null }) {
  const scope = useTaskScope();
  // Another session can archive a version while a cached card is still fresh.
  // Verify availability whenever the user returns to the document list.
  const documents = useQuery({ ...documentListOptions(scope), staleTime: 0 });
  const available =
    documents.isSuccess && documents.isFetchedAfterMount ? documents.data : undefined;
  const selection = useDocumentSelection(available);
  return (
    <div className="workspace-content">
      <div className="page-intro">
        <h1>Документы</h1>
        <p>Загрузите BRD, чтобы получить быстрый эскиз или извлечь требования.</p>
      </div>
      {!available && documents.isFetching && <p role="status">Загружаем документы…</p>}
      {documents.isError && (
        <QueryError
          error={documents.error}
          retry={() => {
            void documents.refetch();
          }}
        />
      )}
      <DocumentLibrary documents={available} compareId={compareId} selection={selection} />
      <AnalysisForm
        selected={selection.selected}
        scope={selection.scope}
        setScope={selection.setScope}
      />
    </div>
  );
}
