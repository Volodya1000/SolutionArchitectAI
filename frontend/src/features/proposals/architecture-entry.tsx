import { PrepareWorkspace } from './prepare-workspace';
import { useQuery } from '@tanstack/react-query';
import { entryError, type DraftView } from '../../shared/api/resources/architecture-entry';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { architectureDraftOptions } from '../../shared/api/queries/workspace-queries';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { AnalysisBasis } from './analysis-basis';
import { CatalogImport } from './catalog-import';
import { ProposalDiscussion } from './proposal-discussion';
import { useEntryCommand } from './use-entry-command';
export function ArchitectureEntry() {
  const { taskId, key } = useTaskScope();
  const draft = useQuery({
    ...architectureDraftOptions(key, taskId),
    retry: false,
  });
  const command = useEntryCommand();
  if (draft.isPending) return <p role="status">Загружаем основание модели…</p>;
  if (draft.isError)
    return (
      <QueryError
        error={draft.error}
        retry={() => {
          void draft.refetch();
        }}
      />
    );
  return (
    <>
      <AnalysisBasis draft={draft.data} command={command} />
      <EntryCommandStatus command={command} />
      <PreparedArchitecture draft={draft.data} command={command} />
    </>
  );
}

function EntryCommandStatus({ command }: { command: ReturnType<typeof useEntryCommand> }) {
  return (
    <>
      {command.mutation.isPending && <p role="status">Проверяем и сохраняем основание…</p>}
      {command.mutation.isError && <p role="alert">{entryError(command.mutation.error)}</p>}
      {command.pending && !command.mutation.isPending && (
        <div className="notice">
          <p>
            Исход команды не подтверждён. Повтор сохранит исходные анализ, цикл, редакцию и
            содержимое каталога.
          </p>
          <Button
            onClick={() => {
              if (command.pending) command.mutation.mutate(command.pending);
            }}
          >
            Проверить / повторить импорт
          </Button>
        </div>
      )}
    </>
  );
}

function PreparedArchitecture({
  draft,
  command,
}: {
  draft: DraftView | null;
  command: ReturnType<typeof useEntryCommand>;
}) {
  if (!draft) return null;
  if (!draft.validation.valid)
    return (
      <p role="alert">
        Текущий черновик не прошёл структурную проверку. Исправьте его до подготовки предложений.
      </p>
    );
  const model = draft.model;
  if (!model?.analysis) return null;
  return (
    <>
      {model.objects.length === 0 && model.views.length === 0 ? (
        <>
          {draft.base_head ? (
            <ProposalDiscussion initial={draft} key={draft.version} />
          ) : (
            <PrepareWorkspace key={draft.version} />
          )}
          <details open={command.pending?.kind === 'catalog'}>
            <summary>Импортировать готовый каталог JSON</summary>
            <CatalogImport key={draft.version} draft={draft} command={command} />
          </details>
        </>
      ) : (
        <AvailableViews draft={draft} />
      )}
      {model.views.length > 0 && <ProposalDiscussion />}
    </>
  );
}

function AvailableViews({ draft }: { draft: DraftView }) {
  return (
    <section className="entry-panel">
      <h2>Доступные виды</h2>
      {Boolean(draft.model?.views.length) && (
        <TaskLink className="text-link" to="/model">
          Открыть архитектурные схемы
        </TaskLink>
      )}
      <p>
        Черновик №{draft.version}. Каталог: {draft.model?.objects.length ?? 0} объектов.
      </p>
      <ul>
        {draft.model?.views.map((view) => (
          <li key={view.id}>{view.name}</li>
        ))}
      </ul>
      {draft.model?.views.length === 0 && (
        <p>Именованных видов нет. Для предложения требуется существующий логический вид.</p>
      )}
    </section>
  );
}
