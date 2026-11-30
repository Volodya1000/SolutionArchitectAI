import { useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { scopeKey } from '../../shared/api/client';
import {
  createDiagram,
  diagramError,
  diagramSources,
  diagramViews,
} from '../../shared/api/diagrams';
import { Button } from '../../shared/ui/button';

export function DiagramPicker({ taskId, chatId }: { taskId: string; chatId: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="diagram-picker">
      <Button variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>
        Показать схему модели
      </Button>
      {open && <DiagramForm taskId={taskId} chatId={chatId} />}
    </div>
  );
}

function DiagramForm({ taskId, chatId }: { taskId: string; chatId: string }) {
  const [sourceKey, setSourceKey] = useState('');
  const sources = useQuery({
    queryKey: [...scopeKey, 'diagram-sources', taskId],
    queryFn: () => diagramSources(taskId),
  });
  const selected = sources.data?.find((choice) => JSON.stringify(choice.source) === sourceKey);
  return (
    <div className="diagram-form">
      <label>
        Редакция
        <select
          aria-label="Редакция"
          value={sourceKey}
          onChange={(event) => setSourceKey(event.target.value)}
        >
          <option value="">Выберите редакцию</option>
          {sources.data?.map((choice) => (
            <option key={JSON.stringify(choice.source)} value={JSON.stringify(choice.source)}>
              {choice.label}
            </option>
          ))}
        </select>
      </label>
      {sources.isPending && <p role="status">Загружаем редакции…</p>}
      {sources.isError && <p role="alert">{diagramError(sources.error)}</p>}
      {sources.data?.length === 0 && (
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
          key={JSON.stringify(selected.source)}
          taskId={taskId}
          chatId={chatId}
          source={selected.source}
        />
      )}
    </div>
  );
}

function ViewForm({
  taskId,
  chatId,
  source,
}: {
  taskId: string;
  chatId: string;
  source: Parameters<typeof diagramViews>[1];
}) {
  const client = useQueryClient();
  const [viewId, setViewId] = useState('');
  const operation = useRef(crypto.randomUUID());
  const views = useQuery({
    queryKey: [...scopeKey, 'diagram-views', taskId, source],
    queryFn: () => diagramViews(taskId, source),
  });
  const selected = viewId || views.data?.views[0]?.id;
  const create = useMutation({
    retry: false,
    mutationFn: () =>
      createDiagram(taskId, chatId, {
        operation_id: operation.current,
        source,
        view_id: selected ?? '',
        profile: 'light-v1',
      }),
    onSuccess: async () => {
      operation.current = crypto.randomUUID();
      await client.invalidateQueries({ queryKey: [...scopeKey, 'chat', chatId] });
      await client.invalidateQueries({
        queryKey: [...scopeKey, 'diagram-messages', taskId, chatId],
      });
    },
  });
  return (
    <div className="diagram-form">
      <label>
        Представление
        <select
          aria-label="Представление"
          value={selected ?? ''}
          disabled={create.isPending}
          onChange={(event) => {
            setViewId(event.target.value);
            operation.current = crypto.randomUUID();
            create.reset();
          }}
        >
          {views.data?.views.map((view) => (
            <option key={view.id} value={view.id}>
              {view.name}
            </option>
          ))}
        </select>
      </label>
      <ViewStatus query={views} />
      <Button disabled={!selected || create.isPending} onClick={() => create.mutate()}>
        {create.isPending ? 'Строим схему…' : 'Добавить схему в чат'}
      </Button>
      {create.isError && <p role="alert">{diagramError(create.error)}</p>}
      {create.isSuccess && <p role="status">Схема сохранена в истории чата.</p>}
    </div>
  );
}

function ViewStatus({
  query,
}: {
  query: UseQueryResult<Awaited<ReturnType<typeof diagramViews>>>;
}) {
  if (query.isPending) return <p role="status">Загружаем виды…</p>;
  if (query.isError) return <p role="alert">{diagramError(query.error)}</p>;
  if (query.data.views.length === 0) return <p>В этой редакции нет представлений.</p>;
  return null;
}
