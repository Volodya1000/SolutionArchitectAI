import { useSearchParams } from 'react-router';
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
  const [search] = useSearchParams();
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
      {matchesSelection(draft.data, search) && (
        <PreparedArchitecture draft={draft.data} command={command} />
      )}
    </>
  );
}

function matchesSelection(draft: DraftView | null, search: URLSearchParams) {
  const source = draft?.model?.analysis;
  if (!source) return false;
  return (
    (!search.has('run') || search.get('run') === source.run_id) &&
    (!search.has('cycle') || search.get('cycle') === String(source.cycle)) &&
    (!search.has('resume') || search.get('resume') === String(source.resume_version))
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

function justImported(command: ReturnType<typeof useEntryCommand>, draft: DraftView) {
  const mutation = command.mutation;
  return (
    mutation.isSuccess &&
    mutation.variables.kind === 'analysis' &&
    mutation.data.version === draft.version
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
            <PrepareWorkspace key={draft.version} prepared={justImported(command, draft)} />
          )}
          <details open={command.pending?.kind === 'catalog'}>
            <summary>Импортировать готовый каталог JSON</summary>
            <p>
              Необязательно. Если у команды уже есть перечень систем и компонентов, можно взять его
              из другого инструмента или заполнить шаблон вручную. Для первой схемы по BRD этот файл
              не нужен.
            </p>
            <CatalogImport key={draft.version} draft={draft} command={command} />
          </details>
        </>
      ) : (
        <AvailableViews draft={draft} />
      )}
      {model.views.length > 0 && <ModelActions draft={draft} />}
    </>
  );
}

function ModelActions({ draft }: { draft: DraftView }) {
  const [search] = useSearchParams();
  return (
    <>
      {canRebuild(draft) && <ProposalDiscussion initial={draft} key={draft.version} />}
      <details open={search.has('chat')}>
        <summary>Изменить отдельный элемент модели</summary>
        <ProposalDiscussion />
      </details>
    </>
  );
}
function canRebuild(draft: DraftView) {
  const model = draft.model;
  return Boolean(
    draft.base_head &&
    model &&
    model.views.length === 1 &&
    model.objects.length &&
    model.objects.every((item) => item.attributes.some((a) => a.name === 'design_origin')),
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
        Сохранённая редакция №{draft.version} · Объектов в модели —{' '}
        {draft.model?.objects.length ?? 0}
      </p>
      <p>
        Копия требований и связь с Git тоже получают номер редакции. Номер показывает историю
        сохранений, а не количество вариантов схемы.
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
