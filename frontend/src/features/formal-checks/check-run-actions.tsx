import type { DiagramSource } from '../../shared/api/resources/diagrams';
import {
  startFormalChecks,
  startFormalChecksSchema,
  type CheckReceipt,
  type CheckRun,
} from '../../shared/api/resources/formal-checks';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { CheckCommandStatus } from './check-command-status';
import { useCheckCommand } from './use-check-command';

export function CheckRunActions({
  source,
  run,
  started,
}: {
  source: DiagramSource;
  run: CheckRun | null;
  started: (receipt: CheckReceipt) => Promise<void>;
}) {
  const { taskId } = useTaskScope();
  const command = useCheckCommand({
    key: `pending-formal-check:${taskId}`,
    schema: startFormalChecksSchema,
    execute: (input) => startFormalChecks(taskId, input),
    onSuccess: started,
  });
  const queued = run?.status === 'queued';
  return (
    <div>
      <Button
        disabled={command.blocked || queued}
        onClick={() => command.mutation.mutate({ operation_id: crypto.randomUUID(), source })}
      >
        {command.mutation.isPending
          ? 'Сохраняем запуск…'
          : queued
            ? 'Проверка ожидает выполнения'
            : run
              ? 'Повторить формальные проверки'
              : 'Запустить формальные проверки'}
      </Button>
      <CheckCommandStatus
        error={command.mutation.error}
        pending={command.pending !== null}
        running={command.mutation.isPending}
        replay={() => {
          if (command.pending) command.mutation.mutate(command.pending);
        }}
      />
    </div>
  );
}
