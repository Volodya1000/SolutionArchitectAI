import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router';
import { Upload } from 'lucide-react';
import type { RepositoryHistory } from '../../shared/api/resources/repository';
import {
  publicationError,
  publicationFailure,
  publicationReceipt,
  terminalPublication,
} from '../../shared/api/resources/publications';
import { Button } from '../../shared/ui/button';
import { usePublication } from './use-publication';
import { useRepositoryPublication } from './publication-controller';
import { RepositoryDiffSummary, RepositoryModelDiff } from './model-diff';
import { DraftBaseReview } from './base-review';

type PublicationState = ReturnType<typeof usePublication>;
type PublicationController = ReturnType<typeof useRepositoryPublication>;

export function RepositoryPublication({ history }: { history: RepositoryHistory }) {
  const controller = useRepositoryPublication(history);
  const panel = useRef<HTMLElement>(null);
  const { hash } = useLocation();
  useEffect(() => {
    if (hash !== '#publication') return;
    panel.current?.scrollIntoView?.({ block: 'start' });
    panel.current?.focus({ preventScroll: true });
  }, [hash]);
  return (
    <section
      id="publication"
      ref={panel}
      tabIndex={-1}
      className="repository-panel"
      aria-labelledby="repository-publish-title"
    >
      <h2 id="repository-publish-title">
        <Upload size={18} aria-hidden="true" />
        Публикация рабочей редакции
      </h2>
      <p className="repository-description">
        Выберите принятую редакцию, рассмотрите её изменения и опубликуйте отдельной командой в
        ветку задачи.
      </p>
      <PublicationForm controller={controller} history={history} />
      <PublicationFeedback state={controller.state} />
      <DraftBaseReview history={history} onAccepted={controller.choose} />
    </section>
  );
}
function PublicationForm({
  controller,
  history,
}: {
  controller: PublicationController;
  history: RepositoryHistory;
}) {
  const { busy, reason, changeReason, version } = controller;
  return (
    <form
      className="repository-publish-form"
      onSubmit={(event) => {
        event.preventDefault();
        controller.publish();
      }}
    >
      <div className="repository-choice-row">
        <label>
          Кандидат на публикацию
          <select
            disabled={busy || !history.drafts.length}
            value={version ?? ''}
            onChange={(event) => controller.choose(Number(event.target.value))}
          >
            {version === null && <option value="">Нет рабочей редакции</option>}
            {history.drafts.map((draft) => (
              <option key={draft.version} value={draft.version}>
                Черновик №{draft.version} ·{' '}
                {draft.version === history.status.draft_version
                  ? 'текущая редакция'
                  : 'прошлая редакция'}
              </option>
            ))}
          </select>
        </label>
      </div>
      <PublicationPreview controller={controller} currentVersion={history.status.draft_version} />
      <label>
        Причина публикации
        <textarea
          required
          maxLength={4000}
          rows={2}
          placeholder="Какое решение фиксируем и зачем"
          value={reason}
          disabled={busy || controller.published}
          onChange={(event) => changeReason(event.target.value)}
        />
      </label>
      {controller.block && <p className="repository-warning">{controller.block}</p>}
      <CandidateValidation draft={controller.draft} />
      {controller.wrongBase && (
        <p className="repository-warning">
          База выбранной редакции отличается от HEAD. Для текущего черновика рассмотрите и примите
          новое основание ниже.
        </p>
      )}
      {controller.published ? (
        <p role="status" className="repository-success">
          Черновик №{version} опубликован в рабочей ветке.
        </p>
      ) : (
        <Button type="submit" disabled={controller.disabled}>
          <Upload size={16} aria-hidden="true" />
          Опубликовать редакцию
        </Button>
      )}
      <SnapshotIdentity preview={controller.preview} expectedHead={controller.expectedHead} />
    </form>
  );
}
function CandidateValidation({ draft }: { draft: PublicationController['draft'] }) {
  if (!draft || draft.valid) return null;
  return (
    <p role="alert">Редакция не прошла структурную проверку. Исправьте её перед публикацией.</p>
  );
}
function PublicationPreview({
  controller,
  currentVersion,
}: {
  controller: PublicationController;
  currentVersion: number | null;
}) {
  const { review, preview, version, confirmed } = controller;
  return (
    <>
      {review.isFetching && <p role="status">Проверяем выбранный снимок и читаем изменения…</p>}
      {review.isError && (
        <div role="alert" className="repository-warning">
          <p>{publicationError(review.error)}</p>
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              void review.refetch();
            }}
          >
            Обновить diff
          </Button>
        </div>
      )}
      {preview && (
        <>
          <RepositoryDiffSummary diff={preview.diff} />
          <details className="repository-review-details">
            <summary>
              Рассмотреть изменения черновика №{version} · изменений: {preview.diff.entities.length}
            </summary>
            <RepositoryModelDiff
              diff={preview.diff}
              label={`Изменения черновика №${String(version)} относительно HEAD`}
            />
            <Button
              type="button"
              variant="ghost"
              disabled={controller.busy || review.isFetching}
              onClick={() => {
                controller.confirm(false);
                void review.refetch();
              }}
            >
              Обновить рассмотренный diff
            </Button>
          </details>
          {version !== currentVersion && (
            <div className="repository-warning">
              <strong>Вы публикуете прошлую редакцию №{version}</strong>
              <p>
                Черновик №{currentVersion} сохранится без изменений. Перед его публикацией
                потребуется рассмотреть diff на новом HEAD и принять новое основание.
              </p>
            </div>
          )}
          <label className="repository-confirmation">
            <input
              type="checkbox"
              checked={confirmed}
              disabled={controller.busy || review.isFetching}
              onChange={(event) => controller.confirm(event.target.checked)}
            />
            <span>Я рассмотрел изменения черновика №{version} и последствия публикации</span>
          </label>
        </>
      )}
    </>
  );
}
function SnapshotIdentity({
  preview,
  expectedHead,
}: {
  preview: PublicationController['preview'];
  expectedHead: string | null;
}) {
  if (!preview) return null;
  return (
    <details>
      <summary>Неизменяемый снимок и основание</summary>
      <p>
        Ожидаемый HEAD: <code>{expectedHead ?? 'Не задан'}</code>
      </p>
      <p>
        Digest черновика: <code>{preview.draft_digest}</code>
      </p>
      <p>
        База черновика: <code>{preview.draft_base ?? 'Не задана'}</code>
      </p>
    </details>
  );
}
function PublicationFeedback({ state }: { state: PublicationState }) {
  const receipt = publicationReceipt(state.outcome);
  const settled = state.outcome && terminalPublication(state.outcome);
  const error = settled ? null : (state.mutation.error ?? state.operation.error);
  return (
    <>
      {state.mutation.isPending && <p role="status">Проверяем редакцию и публикуем…</p>}
      {error && (
        <p role="alert" className="repository-warning">
          {publicationError(error)}
        </p>
      )}
      {receipt && (
        <>
          <p role="status" className="repository-success">
            Подтверждена публикация №{receipt.draft_version} в рабочей ветке.
          </p>
          <details>
            <summary>Технические сведения публикации</summary>
            <p>
              Подтверждённый commit: <code>{receipt.commit_sha}</code>
            </p>
          </details>
        </>
      )}
      <PublicationOutcome state={state} />
      <PublicationRetry state={state} />
    </>
  );
}
function PublicationOutcome({ state }: { state: PublicationState }) {
  if (!state.outcome || !('outcome' in state.outcome)) return null;
  const outcome = state.outcome;
  return (
    <>
      {outcome.error && (
        <p role="alert" className="repository-warning">
          {publicationFailure(outcome.error.code)}
        </p>
      )}
      {outcome.diagnostic && (
        <details>
          <summary>Техническая диагностика публикации</summary>
          <p>{outcome.diagnostic}</p>
        </details>
      )}
      {outcome.outcome === 'pending' && (
        <p role="status">
          {outcome.recovery_status === 'reconciliation_required'
            ? 'Требуется сверка Git и журнала операции.'
            : 'Операция ещё выполняется.'}
        </p>
      )}
    </>
  );
}
function PublicationRetry({ state }: { state: PublicationState }) {
  const pending = state.pending;
  const reconciliation =
    state.outcome &&
    'outcome' in state.outcome &&
    state.outcome.recovery_status === 'reconciliation_required';
  if (!pending) return null;
  return (
    <div className="repository-warning">
      <p>
        Результат команды №{pending.draft_version} ещё не подтверждён. Проверка использует
        сохранённые причину, версию, HEAD и идентификатор операции.
      </p>
      <details>
        <summary>Сведения о сохранённой команде</summary>
        <code>{pending.operation_id}</code>
      </details>
      <Button
        variant="ghost"
        disabled={state.mutation.isPending || state.operation.isFetching || Boolean(reconciliation)}
        onClick={() => {
          state.mutation.mutate({ command: pending, recover: true });
        }}
      >
        Проверить / повторить публикацию
      </Button>
    </div>
  );
}
