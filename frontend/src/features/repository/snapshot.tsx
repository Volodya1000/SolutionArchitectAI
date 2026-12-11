import { useQuery } from '@tanstack/react-query';
import { FileJson, LockKeyhole } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTaskScope } from '../../shared/api/scope/task-context';
import {
  repositoryFiles,
  repositoryDraft,
  type RevisionFiles,
} from '../../shared/api/resources/repository';
import { Button } from '../../shared/ui/button';

export type SnapshotSelection = { kind: 'git'; sha: string } | { kind: 'draft'; version: number };
export function RepositorySnapshot({ selection }: { selection: SnapshotSelection }) {
  const scope = useTaskScope();
  const region = useRef<HTMLElement>(null);
  useEffect(() => {
    region.current?.focus();
  }, []);
  const query = useQuery({
    queryKey: [...scope.key, 'repository-snapshot', selection],
    queryFn: async () => {
      if (selection.kind === 'git') return repositoryFiles(scope.taskId, selection.sha);
      const draft = await repositoryDraft(scope.taskId, selection.version);
      return {
        revision: null,
        files: [
          {
            path: `draft-${String(draft.version)}.json`,
            content: draft.canonical_json ?? draft.raw_json,
          },
        ],
      };
    },
    retry: false,
  });
  const [path, setPath] = useState<string | null>(null);
  const selected = query.data?.files.find((file) => file.path === path) ?? query.data?.files[0];
  const revision = query.data?.revision;
  return (
    <section
      className="repository-panel repository-snapshot"
      aria-labelledby="repository-snapshot-title"
      tabIndex={-1}
      ref={region}
    >
      <h2 id="repository-snapshot-title">
        <LockKeyhole size={18} aria-hidden="true" />
        {selection.kind === 'git' ? 'Снимок Git' : `Черновик №${String(selection.version)}`} ·
        только чтение
      </h2>
      <p className="repository-description">
        Доступны только разрешённые JSON-файлы выбранной редакции. Просмотр сохраняет рабочую модель
        и обе ветки.
      </p>
      <SnapshotIdentity revision={revision} selection={selection} />
      {query.isPending && <p role="status">Загружаем закреплённый снимок…</p>}
      {query.isError && (
        <div role="alert" className="repository-warning">
          Снимок недоступен или не прошёл проверку. Текущая модель не подставляется вместо истории.
          <Button
            variant="ghost"
            onClick={() => {
              void query.refetch();
            }}
          >
            Повторить чтение снимка
          </Button>
        </div>
      )}
      {query.data && (
        <>
          <div className="repository-file-layout">
            <nav aria-label="Файлы снимка">
              <ul>
                {query.data.files.map((file) => (
                  <li key={file.path}>
                    <button
                      type="button"
                      aria-pressed={selected?.path === file.path}
                      onClick={() => setPath(file.path)}
                    >
                      <FileJson size={15} aria-hidden="true" />
                      <span>{file.path}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </nav>
            {selected && (
              <div className="repository-file-content">
                <h3>{selected.path}</h3>
                <textarea
                  readOnly
                  rows={16}
                  aria-label={`Содержимое ${selected.path}`}
                  value={selected.content}
                />
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
function SnapshotIdentity({
  revision,
  selection,
}: {
  revision: RevisionFiles['revision'] | null | undefined;
  selection: SnapshotSelection;
}) {
  return (
    (revision || selection.kind === 'git') && (
      <details>
        <summary>Контрольные суммы снимка</summary>
        <dl>
          {selection.kind === 'git' && (
            <>
              <dt>Редакция Git</dt>
              <dd>
                <code>{selection.sha}</code>
              </dd>
            </>
          )}
          {revision && (
            <>
              <dt>Дерево Git</dt>
              <dd>
                <code>{revision.tree_sha}</code>
              </dd>
              <dt>Модель</dt>
              <dd>
                <code>{revision.model_digest}</code>
              </dd>
            </>
          )}
        </dl>
      </details>
    )
  );
}
