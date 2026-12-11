import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft } from 'lucide-react';
import { useLayoutEffect, useRef, useState } from 'react';
import { ApiError } from '../shared/api/api-error';
import { zCreateTask } from '../shared/api/generated/zod.gen';
import { createTask } from '../shared/api/tasks';
import { sessionStore } from '../shared/storage/session-storage';
import { Button } from '../shared/ui/button';
import { projectsKey, projectTasksKey } from './task-selection';

function storedCommand(key: string) {
  try {
    return zCreateTask.safeParse(JSON.parse(sessionStore.get(key) ?? 'null')).data ?? null;
  } catch {
    return null;
  }
}
export function CreateTaskForm({
  projectId,
  select,
  back,
}: {
  projectId: string;
  select: (id: string) => void;
  back: () => void;
}) {
  const client = useQueryClient();
  const key = `create-task:${projectId}`;
  const [command, setCommand] = useState(
    () => storedCommand(key) ?? { operation_id: crypto.randomUUID(), title: '' },
  );
  const [locked, setLocked] = useState(() => storedCommand(key) !== null);
  const input = useRef<HTMLInputElement>(null);
  const active = useRef(true);
  useLayoutEffect(() => {
    active.current = true;
    input.current?.focus();
    return () => {
      active.current = false;
    };
  }, []);
  const mutation = useMutation({
    mutationFn: () => createTask(projectId, command),
    onSuccess: async (binding) => {
      if (storedCommand(key)?.operation_id === command.operation_id) sessionStore.remove(key);
      await client.invalidateQueries({ queryKey: projectTasksKey(projectId) });
      await client.invalidateQueries({ queryKey: projectsKey });
      if (active.current) select(binding.task_id);
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status < 500) {
        if (storedCommand(key)?.operation_id === command.operation_id) sessionStore.remove(key);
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
        setLocked(true);
        sessionStore.set(key, JSON.stringify(command));
        mutation.mutate();
      }}
    >
      <Button type="button" variant="ghost" onClick={back}>
        <ArrowLeft size={15} />К выбору задачи
      </Button>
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
          : mutation.isError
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
