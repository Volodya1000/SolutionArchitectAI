import { useQuery, type UseQueryResult } from '@tanstack/react-query';
import { useState } from 'react';
import { diagramSourcesOptions } from '../../shared/api/queries/diagram-queries';
import {
  diagramSourceKey,
  diagramSources,
  latestDiagramSource,
  type DiagramSource,
} from '../../shared/api/resources/diagrams';
import {
  sketchError,
  sketchKinds,
  type SketchKind,
  type SketchView,
} from '../../shared/api/resources/sketches';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { sessionStore } from '../../shared/storage/session-storage';
import { Button } from '../../shared/ui/button';
import { FormFields } from '../../shared/ui/forms/form-fields';
import { revisionLabel } from '../../shared/ui/labels/revision-label';
import { useSketchCommand } from './use-sketch-command';
import { useChatAction } from '../../shared/ui/navigation/chat-action';

type SketchCommandState = ReturnType<typeof useSketchCommand>;
type SketchFormProps = { taskId: string; chatId: string; kind: SketchKind; parent?: SketchView };
type SourceChoices = Awaited<ReturnType<typeof diagramSources>>;

export function SketchPicker({ taskId, chatId }: { taskId: string; chatId: string }) {
  const command = useSketchCommand(taskId, chatId);
  const [kind, setKind] = useState<SketchKind | null>(() => command.pending?.kind ?? null);
  const panel = useChatAction('sketch', !!kind);
  const blocked = command.mutation.isPending || Boolean(command.pending);
  function choose(next: SketchKind) {
    panel.show(!panel.open || next !== kind);
    setKind(next);
  }
  return (
    <div className="sketch-picker">
      <div className="sketch-type-actions" role="group" aria-label="Эскизы обсуждения">
        <Button
          variant="outline"
          aria-expanded={panel.open && kind === 'data_flow'}
          disabled={blocked && (panel.open || kind !== 'data_flow')}
          onClick={() => choose('data_flow')}
        >
          Эскиз потоков данных
        </Button>
        <Button
          variant="outline"
          aria-expanded={panel.open && kind === 'intersystem'}
          disabled={blocked && (panel.open || kind !== 'intersystem')}
          onClick={() => choose('intersystem')}
        >
          Эскиз взаимодействий
        </Button>
      </div>
      {kind && (
        <div hidden={!panel.open} className="chat-action-sheet">
          <p className="chat-action-hint">
            ИИ нарисует эскиз для обсуждения. Эскиз появится в чате и не изменит черновик.
          </p>
          <SketchFormFields
            key={`${chatId}:${kind}`}
            taskId={taskId}
            chatId={chatId}
            kind={kind}
            command={command}
          />
        </div>
      )}
    </div>
  );
}

export function SketchForm(props: SketchFormProps) {
  const command = useSketchCommand(props.taskId, props.chatId, props.parent?.sketch_id);
  return <SketchFormFields {...props} command={command} />;
}

function useSketchDraft(props: SketchFormProps, command: SketchCommandState) {
  const key = `sketch-draft:${props.taskId}:${props.chatId}:${props.parent?.sketch_id ?? props.kind}`;
  const [instruction, setInstruction] = useState(
    () => command.pending?.instruction ?? sessionStore.get(key) ?? '',
  );
  const [sourceKey, setSourceKey] = useState(() => initialSourceKey(command, props.parent));
  const changeInstruction = (text: string) => {
    setInstruction(text);
    sessionStore.set(key, text);
  };
  return { instruction, changeInstruction, sourceKey, setSourceKey };
}

function initialSourceKey(command: SketchCommandState, parent: SketchView | undefined): string {
  const source = command.pending?.source ?? parent?.source;
  return source ? diagramSourceKey(source) : '';
}

function selectedSource(
  parent: SketchView | undefined,
  choices: SourceChoices | undefined,
  key: string,
): DiagramSource | undefined {
  return (
    parent?.source ??
    (key
      ? choices?.find((choice) => diagramSourceKey(choice.source) === key)?.source
      : latestDiagramSource(choices))
  );
}

function SketchFormFields(props: SketchFormProps & { command: SketchCommandState }) {
  const { taskId, kind, parent, command } = props;
  const { key: scopeKey } = useTaskScope();
  const draft = useSketchDraft(props, command);
  const sources = useQuery({
    ...diagramSourcesOptions(scopeKey, taskId),
    enabled: !parent,
    retry: false,
  });
  const source = selectedSource(parent, sources.data, draft.sourceKey);
  const blocked = command.mutation.isPending || Boolean(command.pending);
  const valid = Boolean(source && draft.instruction.trim() && draft.instruction.length <= 4000);
  const submit = () => {
    if (!source) return;
    command.mutation.mutate({
      operation_id: crypto.randomUUID(),
      source,
      kind,
      instruction: draft.instruction.trim(),
      parent_sketch_id: parent?.sketch_id ?? null,
    });
  };
  return (
    <div className="sketch-form">
      <FormFields
        disabled={blocked}
        legend={parent ? `Правка эскиза · вариант ${parent.version}` : sketchKinds[kind]}
      >
        {parent && (
          <p className="sketch-hint">
            Новая версия эскиза появится в обсуждении. Сохранённая модель останется без изменений.
          </p>
        )}
        {!parent && (
          <SketchSourceChoice sources={sources.data} source={source} select={draft.setSourceKey} />
        )}
        <SketchInstruction
          instruction={draft.instruction}
          change={draft.changeInstruction}
          editing={Boolean(parent)}
        />
        <Button disabled={!valid} onClick={submit}>
          {parent ? 'Получить исправленный эскиз' : 'Подготовить эскиз'}
        </Button>
      </FormFields>
      {!parent && <SketchSourcesStatus sources={sources} />}
      <SketchCommandStatus command={command} />
    </div>
  );
}

function SketchSourceChoice({
  sources,
  source,
  select,
}: {
  sources: SourceChoices | undefined;
  source: DiagramSource | undefined;
  select: (key: string) => void;
}) {
  if (!sources?.length) return null;
  const selected = source ? diagramSourceKey(source) : '';
  return (
    <label>
      Редакция для эскиза
      <select value={selected} onChange={(event) => select(event.target.value)}>
        <option value="">Выберите редакцию</option>
        {sources.map((choice) => (
          <option key={diagramSourceKey(choice.source)} value={diagramSourceKey(choice.source)}>
            {choice.source.kind === 'git'
              ? revisionLabel(choice.label, choice.source.sha)
              : choice.label}
          </option>
        ))}
      </select>
    </label>
  );
}

function SketchInstruction({
  instruction,
  change,
  editing,
}: {
  instruction: string;
  change: (text: string) => void;
  editing: boolean;
}) {
  return (
    <>
      <label>
        {editing ? 'Что изменить в эскизе' : 'Что показать на эскизе'}
        <textarea
          value={instruction}
          maxLength={4000}
          onChange={(event) => change(event.target.value)}
          placeholder={
            editing
              ? 'Уточните условие, состав объектов или направление связи…'
              : 'Укажите фрагмент архитектуры и важные условия…'
          }
        />
      </label>
      <p className="sketch-hint">
        До 4 000 символов.{' '}
        {editing && 'Правка сохранится новым вариантом; исходный останется в истории.'}
      </p>
    </>
  );
}

function SketchSourcesStatus({ sources }: { sources: UseQueryResult<SourceChoices> }) {
  if (sources.isPending) return <p role="status">Загружаем редакции…</p>;
  if (sources.isError)
    return (
      <div role="alert">
        <p>{sketchError(sources.error)}</p>
        <Button
          variant="ghost"
          onClick={() => {
            void sources.refetch();
          }}
        >
          Повторить загрузку редакций
        </Button>
      </div>
    );
  if (sources.data.length === 0)
    return <p>В задаче пока нет сохранённой модели. Сначала сохраните черновик.</p>;
  return null;
}

function SketchCommandStatus({ command }: { command: SketchCommandState }) {
  return (
    <>
      {command.mutation.isPending && (
        <p role="status">Готовим эскиз… Запрос сохранён до подтверждения результата.</p>
      )}
      {command.mutation.isPending && (
        <Button variant="outline" disabled={command.stopped} onClick={command.cancel}>
          Остановить подготовку эскиза
        </Button>
      )}
      {command.stopped && (
        <p role="status">Запрос остановлен. Проверьте историю: результат мог сохраниться.</p>
      )}
      {command.mutation.isError && !command.stopped && (
        <p role="alert">{sketchError(command.mutation.error)}</p>
      )}
      {command.pending && !command.mutation.isPending && (
        <div className="notice">
          <p>
            Результат отправки не подтверждён. Сохранён исходный запрос:{' '}
            {command.pending.instruction}
          </p>
          <Button
            onClick={() => {
              if (command.pending) command.mutation.mutate(command.pending);
            }}
          >
            Проверить / повторить эскиз
          </Button>
        </div>
      )}
      {command.mutation.isSuccess && <p role="status">Эскиз сохранён в истории обсуждения.</p>}
    </>
  );
}
