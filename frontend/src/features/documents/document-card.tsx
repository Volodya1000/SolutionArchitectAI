import { documentVersionsOptions } from '../../shared/api/queries/document-queries';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { type Document, type DocumentVersion } from '../../shared/api/resources/documents';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { documentVersionLabel } from '../../shared/ui/labels/resource-labels';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import { UploadForm } from './upload/upload-form';
import { QuickSketch } from './versions/quick-sketch';
import { LatestVersionChoice } from './versions/latest-version-choice';
import { VersionComparison } from './versions/version-comparison';

export function DocumentCard({
  document,
  selected,
  toggle,
  selectVersion,
  compare,
}: {
  compare: boolean;
  document: Document;
  selected: ReadonlySet<string>;
  toggle: (id: string) => void;
  selectVersion: (ids: string[], id: string) => void;
}) {
  const scope = useTaskScope();
  const [expanded, setExpanded] = useState(compare);
  const versions = useQuery({
    ...documentVersionsOptions(scope, document.file_id),
    enabled: expanded || selected.size > 1,
  });
  return (
    <article className="surface-card document-card">
      <div className="section-heading">
        <div>
          <h2>{document.name}</h2>
          <span className="notice">
            Добавлен {new Date(document.created_at).toLocaleString('ru-RU')}
          </span>
        </div>
        <Button
          variant="outline"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
          aria-label={
            expanded ? `Скрыть историю ${document.name}` : `История версий ${document.name}`
          }
        >
          {expanded ? 'Скрыть историю' : 'История версий и загрузка новой'}
        </Button>
      </div>
      {!expanded && (
        <LatestVersionChoice
          latest={document.latest_version}
          versions={versions.data}
          selected={selected}
          toggle={toggle}
          name={document.name}
        />
      )}
      <DocumentActions document={document} selected={selected} versions={versions.data} />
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
            <>
              <p>Выберите версии для извлечения требований. Для обновления достаточно последней.</p>
              <VersionComparison
                initialOpen={compare}
                versions={versions.data}
                choose={(id) =>
                  selectVersion(
                    versions.data.map((v) => v.version_id),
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
                    </tr>
                  </thead>
                  <tbody>
                    {versions.data.map((version) => (
                      <VersionRow
                        key={version.version_id}
                        version={version}
                        versions={versions.data}
                        selected={selected.has(version.version_id)}
                        toggle={toggle}
                      />
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          <UploadForm fileId={document.file_id} name={document.name} />
        </>
      )}
    </article>
  );
}

function DocumentActions({
  document,
  selected,
  versions,
}: {
  document: Document;
  selected: ReadonlySet<string>;
  versions: DocumentVersion[] | undefined;
}) {
  return (
    <>
      {document.latest_version && (
        <div className="sketch-shortcut">
          <QuickSketch key={document.latest_version.version_id} version={document.latest_version} />
          <small>По последней версии, без подготовки черновика</small>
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
function VersionRow({
  version,
  versions,
  selected,
  toggle,
}: {
  version: DocumentVersion;
  versions: DocumentVersion[];
  selected: boolean;
  toggle: (id: string) => void;
}) {
  const id = version.version_id;
  const [search] = useSearchParams();
  const destination = new URLSearchParams(search);
  destination.set('version', id);
  destination.delete('fragment');
  return (
    <tr>
      <td>
        <input
          type="checkbox"
          checked={selected}
          aria-label={`Анализировать ${documentVersionLabel(version, versions)}`}
          onChange={() => toggle(id)}
        />
      </td>
      <td>
        <Link className="text-link" to={`/documents?${destination.toString()}`}>
          {documentVersionLabel(version, versions)}
        </Link>
      </td>
      <td>
        {version.mime_type}
        <br />
        <span>{version.size.toLocaleString('ru-RU')} Б</span>
      </td>
      <td>{new Date(version.uploaded_at).toLocaleString('ru-RU')}</td>
    </tr>
  );
}
