import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import {
  acceptDraftBase,
  baseCommandSchema,
  reviewDraftBase,
} from '../../shared/api/resources/publication-review';
import { publicationError, publicationUnknown } from '../../shared/api/resources/publications';
import { taskKeys } from '../../shared/api/queries/query-keys';
import type { RepositoryHistory } from '../../shared/api/resources/repository';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { readStoredCommand, saveStoredCommand } from '../../shared/storage/stored-command';
import { Button } from '../../shared/ui/button';
import { RepositoryModelDiff } from './model-diff';

function useBaseReview(
  history: RepositoryHistory,
  onAccepted: (version: number) => void,
  initial: boolean,
) {
  const scope = useTaskScope();
  const client = useQueryClient();
  const key = `repository-base:${scope.taskId}`;
  const [pending, setPending] = useState(() => readStoredCommand(key, baseCommandSchema));
  const [opened, open] = useState(initial);
  const [confirmed, confirm] = useState<string | null>(null);
  const { draft_version: version, observed_head: head } = history.status;
  const review = useQuery({
    queryKey: [...scope.key, 'draft-base-review', version, head],
    queryFn: () => reviewDraftBase(scope.taskId, head ?? '', version ?? 0),
    enabled:
      opened && Boolean(head) && version !== null && !pending && baseReviewNeeded(history.status),
    retry: false,
  });
  const clear = () => {
    saveStoredCommand(key, null);
    setPending(null);
  };
  const mutation = useMutation({
    retry: false,
    mutationFn: async (command: NonNullable<typeof pending>) => {
      saveStoredCommand(key, command);
      setPending(command);
      try {
        const result = await acceptDraftBase(scope.taskId, command);
        clear();
        onAccepted(result.version);
        void client.invalidateQueries({ queryKey: taskKeys(scope.key).repositoryHistory() });
        void client.invalidateQueries({
          queryKey: taskKeys(scope.key).architectureStatus(scope.taskId),
        });
        void client.invalidateQueries({
          queryKey: taskKeys(scope.key).diagramSources(scope.taskId),
        });
        return result;
      } catch (error) {
        if (!publicationUnknown(error)) clear();
        throw error;
      }
    },
  });
  const accept = () => {
    const value = review.data;
    if (
      !value ||
      review.isFetching ||
      mutation.isPending ||
      pending ||
      (!initial && confirmed !== value.reviewed_diff_digest)
    )
      return;
    mutation.mutate({
      operation_id: crypto.randomUUID(),
      expected_version: value.draft_version,
      old_base: value.old_base,
      new_head: value.new_head,
      reviewed_diff_digest: value.reviewed_diff_digest,
    });
  };
  return { pending, opened, open, confirmed, confirm, review, mutation, accept };
}

function showIntroduction(needed: boolean, initial?: boolean) {
  return needed && !initial;
}
function bindingName(history: RepositoryHistory) {
  return history.status.binding.branch_ref?.replace('refs/heads/', '');
}
export function DraftBaseReview({
  history,
  onAccepted,
  initial,
}: {
  initial?: boolean;
  history: RepositoryHistory;
  onAccepted: (version: number) => void;
}) {
  const state = useBaseReview(history, onAccepted, Boolean(initial));
  const { status } = history;
  const needed = baseReviewNeeded(status);
  if (!hasBaseReviewWork(status, state)) return null;
  const review = state.review.isError ? undefined : state.review.data;
  return (
    <section className="repository-base-review" aria-label="Новое основание текущего черновика">
      {initial ? (
        <p>
          Проверьте требования в списке ниже. По кнопке «Использовать эти требования» мы сохраним
          новую редакцию черновика с привязкой к ветке Git <code>{bindingName(history)}</code>.
          Файлы в Git не изменятся.
        </p>
      ) : (
        <h3>Новое основание текущего черновика</h3>
      )}
      {showIntroduction(needed, initial) && (
        <BaseReviewIntroduction state={state} version={status.draft_version} />
      )}
      {state.review.isFetching && (
        <p role="status">Читаем diff текущего черновика на новой базе…</p>
      )}
      {state.review.isError && (
        <div role="alert" className="repository-warning">
          <p>{publicationError(state.review.error)}</p>
          <Button
            variant="ghost"
            onClick={() => {
              void state.review.refetch();
            }}
          >
            Обновить diff базы
          </Button>
        </div>
      )}
      {review && needed && (
        <BaseReviewConfirmation
          state={state}
          initial={initial}
          review={review}
          publishedVersion={
            status.published_head === review.new_head ? status.published_draft_version : null
          }
        />
      )}
      <BaseReviewOutcome state={state} />
    </section>
  );
}

type BaseReviewState = ReturnType<typeof useBaseReview>;
function hasBaseReviewWork(status: RepositoryHistory['status'], state: BaseReviewState) {
  return (
    baseReviewNeeded(status) ||
    Boolean(state.pending) ||
    (Boolean(state.mutation.data) && status.published_draft_version !== status.draft_version)
  );
}
function baseReviewNeeded(status: RepositoryHistory['status']) {
  return (
    status.draft_version !== null &&
    status.published_draft_version !== status.draft_version &&
    status.draft_base !== status.observed_head
  );
}
function BaseReviewIntroduction({
  state,
  version,
}: {
  state: BaseReviewState;
  version: number | null;
}) {
  return (
    <>
      <p>
        Черновик №{version} сохранён на прежней базе. Рассмотрите его изменения относительно текущей
        редакции рабочей ветки. Принятие основания создаст новую редакцию; её публикация потребует
        отдельной команды.
      </p>
      {!state.opened && (
        <Button variant="ghost" onClick={() => state.open(true)}>
          Рассмотреть новое основание черновика №{version}
        </Button>
      )}
    </>
  );
}
function BaseReviewConfirmation({
  state,
  review,
  publishedVersion,
  initial,
}: {
  initial: boolean | undefined;
  state: BaseReviewState;
  review: NonNullable<BaseReviewState['review']['data']>;
  publishedVersion: number | null;
}) {
  const busy = state.mutation.isPending || Boolean(state.pending);
  const confirmed = state.confirmed === review.reviewed_diff_digest;
  return (
    <>
      {!initial && (
        <p className="repository-head-label">
          Новое основание
          <strong>
            {publishedVersion === null
              ? 'Редакция рабочей ветки'
              : `Опубликованная редакция №${String(publishedVersion)}`}
          </strong>
        </p>
      )}
      <details>
        <summary>Технические сведения основания</summary>
        <dl>
          <dt>Новое основание · HEAD</dt>
          <dd>
            <code>{review.new_head}</code>
          </dd>
          <dt>Прежняя база</dt>
          <dd>
            <code>{review.old_base ?? 'Не задана'}</code>
          </dd>
          <dt>Рассмотренный diff · digest</dt>
          <dd>
            <code>{review.reviewed_diff_digest}</code>
          </dd>
        </dl>
      </details>
      <ReviewChanges initial={Boolean(initial)} review={review} />
      {!initial && (
        <label className="repository-confirmation">
          <input
            type="checkbox"
            checked={confirmed}
            disabled={busy}
            onChange={(event) =>
              state.confirm(event.target.checked ? review.reviewed_diff_digest : null)
            }
          />
          <span>Я рассмотрел diff и принимаю новое основание текущего черновика</span>
        </label>
      )}
      <Button
        disabled={(!initial && !confirmed) || busy || state.review.isFetching}
        onClick={state.accept}
      >
        {initial ? 'Использовать эти требования' : 'Принять новое основание'}
      </Button>
    </>
  );
}
function BaseReviewOutcome({ state }: { state: BaseReviewState }) {
  return (
    <>
      {state.mutation.isPending && <p role="status">Сохраняем рассмотренное основание…</p>}
      {state.mutation.isError && (
        <p role="alert" className="repository-warning">
          {publicationError(state.mutation.error)}
        </p>
      )}
      {state.pending && (
        <div className="repository-warning">
          <p>
            Исход принятия базы ещё не подтверждён. Повтор использует исходные версию, основание и
            идентификатор операции.
          </p>
          <Button
            variant="ghost"
            disabled={state.mutation.isPending}
            onClick={() => {
              if (state.pending) state.mutation.mutate(state.pending);
            }}
          >
            Проверить / повторить принятие базы
          </Button>
        </div>
      )}
      {state.mutation.data && (
        <p role="status" className="repository-success">
          Основание принято. Создан черновик №{state.mutation.data.version}; рассмотрите его diff и
          явно опубликуйте исправление.
        </p>
      )}
    </>
  );
}
function ReviewChanges({
  initial,
  review,
}: {
  initial: boolean;
  review: NonNullable<BaseReviewState['review']['data']>;
}) {
  const diff = (
    <RepositoryModelDiff
      diff={review.diff}
      label={
        initial
          ? 'Состав черновика №' + review.draft_version
          : 'Исправление черновика №' + review.draft_version + ' на новой базе'
      }
    />
  );
  if (!initial) return diff;
  const count = (collection: string) =>
    review.diff.entities.filter((item) => item.collection === collection).length;
  const changed = review.diff.entities.filter((item) => item.change !== 'added').length;
  return (
    <>
      <p>
        Требования · {count('requirements')} · Источники · {count('sources')} · Проверки ·{' '}
        {count('checks')}
      </p>
      {changed > 0 && (
        <p role="alert">
          Изменения затрагивают существующие элементы ({changed}). Перед подтверждением проверьте
          детали.
        </p>
      )}
      <details open={changed > 0}>
        <summary>Все изменения по файлам ({review.diff.files.length})</summary>
        {diff}
      </details>
    </>
  );
}
