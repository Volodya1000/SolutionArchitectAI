import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { zTaskBinding } from '../../shared/api/generated/zod.gen';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { type RepositoryHistory, repositoryHistory } from '../../shared/api/resources/repository';
import { resourceRequest } from '../../shared/api/transport/resource-client';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { DraftBaseReview } from '../repository';

function canAttach(status: RepositoryHistory['status']) {
  return (
    status.binding.git_state === 'ready' &&
    status.observed_head &&
    !status.pending_operations.length
  );
}
export function PrepareWorkspace() {
  const scope = useTaskScope();
  const client = useQueryClient();
  const keys = taskKeys(scope.key);
  const [operation] = useState(() => crypto.randomUUID());
  const history = useQuery({
    queryKey: keys.repositoryHistory(),
    queryFn: () => repositoryHistory(scope.taskId),
    retry: false,
  });
  const refresh = async () => {
    await Promise.all([
      history.refetch(),
      client.invalidateQueries({ queryKey: keys.architectureEntry() }),
      client.invalidateQueries({ queryKey: keys.architectureStatus(scope.taskId) }),
    ]);
  };
  const initialize = useMutation({
    retry: false,
    mutationFn: () =>
      resourceRequest('/tasks/' + scope.taskId + '/architecture/initialize', zTaskBinding, {
        method: 'POST',
        body: JSON.stringify({ operation_id: operation }),
      }),
    onSuccess: refresh,
  });
  const status = history.data?.status;
  if (history.isPending) return <p role="status">Проверяем, куда сохранить проект…</p>;
  if (history.isError || !status)
    return (
      <section role="alert">
        Не удалось проверить хранилище задачи.{' '}
        <Button onClick={() => void refresh()}>Проверить снова</Button>
      </section>
    );
  const empty = status.binding.git_state === 'uninitialized';
  return (
    <section className="entry-panel">
      <h2>Подготовка к первой схеме</h2>
      {empty ? (
        <>
          <p>
            Анализ принят. Для этой задачи ещё нет рабочей ветки, в которой будут храниться версии
            архитектуры. Подготовьте её один раз, затем подтвердите перенос черновика. Публикации не
            будет.
          </p>
          <Button disabled={initialize.isPending} onClick={() => initialize.mutate()}>
            {initialize.isPending ? 'Готовим рабочую ветку…' : 'Подготовить рабочую ветку'}
          </Button>
          {initialize.isError && (
            <p role="alert">
              Не удалось подтвердить создание ветки.{' '}
              <Button variant="ghost" onClick={() => void refresh()}>
                Проверить состояние
              </Button>
            </p>
          )}
        </>
      ) : canAttach(status) && history.data ? (
        <DraftBaseReview history={history.data} onAccepted={() => void refresh()} initial />
      ) : (
        <p>
          Хранилище ещё не готово. <TaskLink to="/repository">Проверить состояние задачи</TaskLink>{' '}
          <Button variant="ghost" onClick={() => void refresh()}>
            Проверить снова
          </Button>
        </p>
      )}
    </section>
  );
}
