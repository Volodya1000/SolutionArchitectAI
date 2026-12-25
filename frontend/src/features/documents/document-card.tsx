import { useQuery } from '@tanstack/react-query';
import { FilePlus2, History } from 'lucide-react';
import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { documentVersionsOptions } from '../../shared/api/queries/document-queries';
import { type Document, type DocumentVersion } from '../../shared/api/resources/documents';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { documentVersionLabel } from '../../shared/ui/labels/resource-labels';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import { ArchiveButton, type RequestArchive } from './archive-dialog';
import type { DocumentSelection } from './use-document-selection';
import { QuickSketch } from './versions/quick-sketch';
import { LatestVersionChoice } from './versions/latest-version-choice';
import { VersionComparison } from './versions/version-comparison';

type Card = {
  compare: boolean;
  document: Document;
  selection: DocumentSelection;
  request: RequestArchive;
  addVersion: (fileId: string) => void;
};

export function DocumentCard({ document, selection, compare, request, addVersion }: Card) {
  const scope = useTaskScope();
  const [expanded, setExpanded] = useState(compare);
  const versions = useQuery({
    ...documentVersionsOptions(scope, document.file_id),
    enabled: expanded,
  });
  return (
    <article className="surface-card document-card">
      <DocumentHeading
        document={document}
        expanded={expanded}
        onToggle={() => setExpanded(!expanded)}
        request={request}
        addVersion={addVersion}
      />
      {!document.archived_at && (
        <DocumentActions
          document={document}
          selection={selection}
          versions={versions.data}
          expanded={expanded}
        />
      )}
      {expanded && (
        <>
          {versions.isPending && <p role="status">Загружаем версии…</p>}
          {versions.isError && (
            <QueryError
              error={versions.error}
              retry={() => {
                void versions.refetch();
              }}
            />
          )}
          {versions.data && (
            <VersionHistory
              document={document}
              versions={versions.data}
              compare={compare}
              selection={selection}
              request={request}
            />
          )}
        </>
      )}
    </article>
  );
}

function DocumentHeading({
  document,
  expanded,
  onToggle,
  request,
  addVersion,
}: Pick<Card, 'document' | 'request' | 'addVersion'> & {
  expanded: boolean;
  onToggle: () => void;
}) {
  return (
    <div className="section-heading">
      <div>
        <h2 id={'document-' + document.file_id} tabIndex={-1}>
          {document.name}
        </h2>
        <span className="notice">
          {document.archived_at ? 'В архиве с ' : 'Добавлен '}
          {new Date(document.archived_at ?? document.created_at).toLocaleString('ru-RU')}
        </span>
      </div>
      <div className="document-actions">
        <Button
          variant="outline"
          aria-expanded={expanded}
          onClick={onToggle}
          aria-label={
            expanded ? `Скрыть историю ${document.name}` : `История версий ${document.name}`
          }
        >
          <History size={16} aria-hidden="true" />
          {expanded ? 'Скрыть историю' : 'История версий'}
        </Button>
        {!document.archived_at && (
          <Button
            variant="outline"
            aria-label={'Добавить версию ' + document.name}
            onClick={() => addVersion(document.file_id)}
          >
            <FilePlus2 size={16} aria-hidden="true" />
            Добавить версию
          </Button>
        )}
        <ArchiveButton document={document} request={request} />
      </div>
    </div>
  );
}

function DocumentActions({
  document,
  selection: { selected, toggle },
  versions,
  expanded,
}: Pick<Card, 'document' | 'selection'> & {
  versions: DocumentVersion[] | undefined;
  expanded: boolean;
}) {
  const hasArchive = document.archived_version_ids.length > 0;
  if (!document.latest_version && hasArchive)
    return (
      <p className="notice">
        Все версии в архиве. Восстановите версию из истории или добавьте новую.
      </p>
    );
  return (
    <>
      {!expanded && (
        <LatestVersionChoice
          latest={document.latest_version}
          versions={versions}
          selected={selected}
          toggle={toggle}
          name={document.name}
          hasArchive={hasArchive}
        />
      )}
      {document.latest_version && (
        <div className="sketch-shortcut">
          <QuickSketch key={document.latest_version.version_id} version={document.latest_version} />
          <small>По последней доступной версии, без подготовки черновика</small>
        </div>
      )}
      {versions && versions.filter((v) => selected.has(v.version_id)).length > 1 && (
        <p className="notice" role="alert">
          Выбрано несколько версий «{document.name}». ИИ прочтёт их вместе и может найти
          противоречия. Для обновления выберите только новую версию.
        </p>
      )}
    </>
  );
}

type HistoryProps = Omit<Card, 'addVersion'> & { versions: DocumentVersion[] };

function VersionHistory({ document, versions, compare, selection, request }: HistoryProps) {
  return (
    <>
      {!document.archived_at && document.latest_version && (
        <p>
          Выберите версии для извлечения требований. Для обновления достаточно последней доступной.
        </p>
      )}
      <VersionComparison
        initialOpen={compare}
        versions={versions}
        archivedIds={document.archived_version_ids}
        choose={(id) =>
          selection.selectVersion(
            versions.map((v) => v.version_id),
            id,
          )
        }
      />
      <div className="table-scroll">
        <table className="workspace-table document-version-table">
          <caption className="sr-only">Версии {document.name}</caption>
          <thead>
            <tr>
              <th>Анализ</th>
              <th>Версия</th>
              <th>Тип и размер</th>
              <th>Загружена</th>
              {!document.archived_at && <th>Действие</th>}
            </tr>
          </thead>
          <tbody>
            {versions.map((version) => (
              <VersionRow
                key={version.version_id}
                document={document}
                version={version}
                versions={versions}
                selection={selection}
                request={request}
              />
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function VersionRow({
  document,
  version,
  versions,
  selection,
  request,
}: Omit<HistoryProps, 'compare'> & { version: DocumentVersion }) {
  const id = version.version_id;
  const archived = document.archived_version_ids.includes(id);
  const [search] = useSearchParams();
  const destination = new URLSearchParams(search);
  destination.set('version', id);
  destination.delete('fragment');
  return (
    <tr>
      <td>
        <input
          type="checkbox"
          checked={selection.selected.has(id)}
          disabled={archived}
          aria-label={`Анализировать ${documentVersionLabel(version, versions)}`}
          onChange={() => selection.toggle(id)}
        />
      </td>
      <td>
        <Link className="text-link" to={`/documents?${destination.toString()}`}>
          {documentVersionLabel(version, versions)}
        </Link>
        {archived && <small className="archive-label">В архиве</small>}
      </td>
      <td>
        {version.mime_type}
        <br />
        <span>{version.size.toLocaleString('ru-RU')} Б</span>
      </td>
      <td>{new Date(version.uploaded_at).toLocaleString('ru-RU')}</td>
      {!document.archived_at && (
        <td>
          <ArchiveButton
            document={document}
            request={request}
            version={version}
            versions={versions}
          />
        </td>
      )}
    </tr>
  );
}
