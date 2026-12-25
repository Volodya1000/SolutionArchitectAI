import { useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import {
  diagramSourcesOptions,
  diagramViewsOptions,
} from '../../shared/api/queries/diagram-queries';
import {
  createDiagram,
  diagramSourceKey,
  readModelView,
  latestDiagramSource,
  diagramError,
  diagramViews,
  type DiagramSource,
} from '../../shared/api/resources/diagrams';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { revisionLabel } from '../../shared/ui/labels/revision-label';
import { useChatAction } from '../../shared/ui/navigation/chat-action';

export function DiagramPicker({ taskId, chatId }: { taskId: string; chatId: string }) {
  const panel = useChatAction('diagram');
  return (
    <div className="diagram-picker">
      <Button variant="outline" aria-expanded={panel.open} onClick={() => panel.show(!panel.open)}>
        Выбрать схему
      </Button>
      {panel.mounted && (
        <div hidden={!panel.open} className="chat-action-sheet">
          <DiagramForm taskId={taskId} chatId={chatId} />
        </div>
      )}
    </div>
  );
}

export function PinnedDiagramAction({
  taskId,
  chatId,
  source,
  viewId,
  label,
}: {
  taskId: string;
  chatId: string;
  source: DiagramSource;
  viewId: string;
  label: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="proposal-pinned-diagram">
      <Button variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>
        {label}
      </Button>
      {open && (
        <>
          <p>{source.kind === 'draft' ? `Черновик №${String(source.version)}` : 'Git-редакция'}</p>
          {source.kind === 'git' && (
            <details>
              <summary>Сведения о редакции</summary>
              <code>{source.sha}</code>
            </details>
          )}
          <ViewForm taskId={taskId} chatId={chatId} source={source} initialViewId={viewId} />
        </>
      )}
    </div>
  );
}

function selectSource(options: readonly { source: DiagramSource }[], sourceKey: string) {
  return sourceKey
    ? options.find((choice) => JSON.stringify(choice.source) === sourceKey)?.source
    : latestDiagramSource(options);
}

function DiagramForm({ taskId, chatId }: { taskId: string; chatId: string }) {
  const { key: scopeKey } = useTaskScope();
  const [sourceKey, setSourceKey] = useState('');
  const sources = useQuery({
    ...diagramSourcesOptions(scopeKey, taskId),
  });
  const options = sources.data ?? [];
  const selected = selectSource(options, sourceKey);
  return (
    <div className="diagram-form">
      {options.length > 0 && (
        <label>
          Редакция
          <select
            aria-label="Редакция"
            value={selected ? JSON.stringify(selected) : ''}
            onChange={(event) => setSourceKey(event.target.value)}
          >
            <option value="">Выберите редакцию</option>
            {options.map((choice) => (
              <option key={JSON.stringify(choice.source)} value={JSON.stringify(choice.source)}>
                {choice.source.kind === 'git'
                  ? revisionLabel(choice.label, choice.source.sha)
                  : choice.label}
              </option>
            ))}
          </select>
        </label>
      )}
      {sources.isPending && <p role="status">Загружаем редакции…</p>}
      {sources.isError && <p role="alert">{diagramError(sources.error)}</p>}
      {sources.isSuccess && options.length === 0 && (
        <p>В задаче пока нет сохранённой модели. Сначала сохраните черновик.</p>
      )}
      <Button
        variant="ghost"
        onClick={() => {
          void sources.refetch();
        }}
      >
        Обновить редакции
      </Button>
      {selected && (
        <ViewForm
          key={JSON.stringify(selected)}
          taskId={taskId}
          chatId={chatId}
          source={selected}
        />
      )}
    </div>
  );
}

function ViewForm({
  taskId,
  chatId,
  source,
  initialViewId = '',
}: {
  taskId: string;
  chatId: string;
  source: Parameters<typeof diagramViews>[1];
  initialViewId?: string;
}) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  const [viewId, setViewId] = useState(initialViewId);
  const operation = useRef(crypto.randomUUID());
  const views = useQuery({
    ...diagramViewsOptions(scopeKey, taskId, source),
  });
  const selected = selectedDiagramView(views.data, viewId);
  const options = views.data?.views ?? [];
  const chosen = options.find((view) => view.id === selected);
  const create = useMutation({
    retry: false,
    mutationFn: () =>
      createDiagram(taskId, chatId, {
        operation_id: operation.current,
        source,
        view_id: selected,
        profile: 'light-v1',
      }),
    onSuccess: async () => {
      operation.current = crypto.randomUUID();
      await client.invalidateQueries({ queryKey: taskKeys(scopeKey).chat(chatId) });
      await client.invalidateQueries({
        queryKey: taskKeys(scopeKey).diagramMessages(taskId, chatId),
      });
    },
  });
  return (
    <div className="diagram-form">
      {options.length > 0 && (
        <label>
          Представление
          <select
            aria-label="Представление"
            value={selected}
            disabled={create.isPending}
            onChange={(event) => {
              setViewId(event.target.value);
              operation.current = crypto.randomUUID();
              create.reset();
            }}
          >
            {options.map((view) => (
              <option key={view.id} value={view.id}>
                {view.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <ViewStatus query={views} />
      {chosen && (
        <>
          {!initialViewId && <DiagramPreview taskId={taskId} source={source} view={chosen} />}
          <p className="chat-action-hint">
            Снимок этой схемы сохранится в истории без запроса к ИИ. Черновик не изменится.
          </p>
          <Button disabled={create.isPending} onClick={() => create.mutate()}>
            {create.isPending ? 'Строим схему…' : 'Добавить в историю чата'}
          </Button>
        </>
      )}
      {create.isError && <p role="alert">{diagramError(create.error)}</p>}
      {create.isSuccess && <p role="status">Схема сохранена в истории чата.</p>}
    </div>
  );
}

function DiagramPreview({
  taskId,
  source,
  view,
}: {
  taskId: string;
  source: DiagramSource;
  view: { id: string; name: string };
}) {
  const scope = useTaskScope();
  const preview = useQuery({
    queryKey: [...scope.key, 'chat-preview', taskId, source, view.id],
    queryFn: () => readModelView(taskId, source, view.id),
    retry: false,
    staleTime: 60_000,
  });
  const image = preview.data;
  const pinned =
    image &&
    image.projection.view_id === view.id &&
    diagramSourceKey(image.source) === diagramSourceKey(source);
  return (
    <figure className="chat-diagram-preview">
      <figcaption>
        <strong>{view.name}</strong>
        <span>
          {source.kind === 'draft'
            ? 'Черновик №' + source.version
            : revisionLabel('Git', source.sha)}
        </span>
      </figcaption>
      {preview.isPending ? (
        <p role="status">Загружаем миниатюру…</p>
      ) : pinned ? (
        <img
          src={'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(image.svg)}
          alt={'Миниатюра схемы «' + view.name + '»'}
        />
      ) : (
        <p>Миниатюра недоступна. Проверьте название и версию схемы.</p>
      )}
    </figure>
  );
}

function ViewStatus({
  query,
}: {
  query: UseQueryResult<Awaited<ReturnType<typeof diagramViews>>>;
}) {
  if (query.isPending) return <p role="status">Загружаем виды…</p>;
  if (query.isError) return <p role="alert">{diagramError(query.error)}</p>;
  if (query.data.views.length === 0)
    return (
      <p>В этой редакции нет схем. Выберите другую редакцию или примите предложение в черновик.</p>
    );
  return null;
}

function selectedDiagramView(
  views: Awaited<ReturnType<typeof diagramViews>> | undefined,
  viewId: string,
) {
  return viewId || views?.views[0]?.id || '';
}
