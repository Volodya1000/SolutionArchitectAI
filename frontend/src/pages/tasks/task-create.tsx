import { useQueryClient } from '@tanstack/react-query';
import { ArrowLeft } from 'lucide-react';
import { useLayoutEffect, useRef, useState } from 'react';
import { commandOutcomeUnknown } from '../../shared/api/errors/command-errors';
import { useCommandMutation } from '../../shared/hooks/use-command-mutation';
import { zCreateTask } from '../../shared/api/generated/zod.gen';
import { createTask } from '../../shared/api/resources/tasks';
import { readStoredCommand } from '../../shared/storage/stored-command';
import { Button } from '../../shared/ui/button';
import { projectsKey, projectTasksKey } from './task-selection';

export function CreateTaskForm({
  projectId,
  select,
  back,
  initialTitle = '',
}: {
  projectId: string;
  select: (id: string) => void;
  back?: () => void;
  initialTitle?: string;
}) {
  const client = useQueryClient();
  const key = `create-task:${projectId}`;
  const [command, setCommand] = useState(
    () =>
      readStoredCommand(key, zCreateTask) ?? {
        operation_id: crypto.randomUUID(),
        title: initialTitle,
      },
  );
  const [locked, setLocked] = useState(() => readStoredCommand(key, zCreateTask) !== null);
  const input = useRef<HTMLInputElement>(null);
  const active = useRef(true);
  useLayoutEffect(() => {
    active.current = true;
    input.current?.focus();
    input.current?.select();
    return () => {
      active.current = false;
    };
  }, []);
  const { mutation } = useCommandMutation({
    key,
    schema: zCreateTask,
    outcomeUnknown: commandOutcomeUnknown,
    execute: (command) => createTask(projectId, command),
    onSuccess: async (binding) => {
      await client.invalidateQueries({ queryKey: projectTasksKey(projectId) });
      await client.invalidateQueries({ queryKey: projectsKey });
      if (active.current) select(binding.task_id);
    },
    onError: (error) => {
      if (!commandOutcomeUnknown(error)) {
        setLocked(false);
        setCommand((current) => ({ ...current, operation_id: crypto.randomUUID() }));
      }
    },
  });
  return (
    <form
      className="create-task-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (!command.title.trim() || mutation.isPending) return;
        setLocked(true);
        mutation.mutate(command);
      }}
    >
      {back && (
        <Button type="button" variant="ghost" onClick={back}>
          <ArrowLeft size={15} />К выбору задачи
        </Button>
      )}
      {locked && !mutation.isPending && (
        <p className="notice" role="status">
          Результат предыдущего запроса неизвестен. Повторите его, чтобы открыть ту же задачу без
          дубликата.
        </p>
      )}
      <label>
        Название задачи
        <input
          ref={input}
          value={command.title}
          maxLength={200}
          readOnly={locked}
          disabled={mutation.isPending}
          required
          onChange={(event) => setCommand({ ...command, title: event.target.value })}
        />
      </label>
      <Button disabled={!command.title.trim() || mutation.isPending}>
        {mutation.isPending
          ? 'Создаём задачу…'
          : mutation.isError || locked
            ? 'Повторить создание'
            : 'Создать задачу'}
      </Button>
      {mutation.isError && (
        <p className="notice error-text" role="alert">
          Не удалось создать задачу. {mutation.error.message}
        </p>
      )}
    </form>
  );
}
