import { useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router';
import { Upload } from 'lucide-react';
import { useTaskScope } from '../../shared/api/task-context';
import type { RepositoryHistory } from '../../shared/api/repository';
import {
  publicationBlock,
  publicationError,
  publicationFailure,
  publicationReceipt,
  terminalPublication,
} from '../../shared/api/publications';
import { sessionStore } from '../../shared/ui/session-storage';
import { Button } from '../../shared/ui/button';
import { usePublication } from './use-publication';

type PublicationState = ReturnType<typeof usePublication>;
type PublicationController = ReturnType<typeof useRepositoryPublication>;

function publicationCandidate(history: RepositoryHistory) {
  const version = history.status.draft_version;
  const draft = history.drafts.find((entry) => entry.version === version);
  const published = version !== null && history.status.published_draft_version === version;
  const block =
    version === null
      ? 'Сначала примите рабочую редакцию.'
      : publicationBlock(history.status, version);
  const valid = Boolean(draft?.valid && draft.model_digest);
  const label =
    version === null ? 'Нет рабочей редакции' : `Черновик №${String(version)} · текущая редакция`;
  return { version, draft, published, block, valid, label };
}
function useRepositoryPublication(history: RepositoryHistory) {
  const scope = useTaskScope();
  const state = usePublication(scope.taskId, history.drafts);
  const reasonKey = `repository-reason:${scope.taskId}`;
  const [reason, setReason] = useState(() => sessionStore.get(reasonKey) ?? '');
  const candidate = publicationCandidate(history);
  const busy = state.mutation.isPending || Boolean(state.pending);
  const disabled =
    busy || candidate.published || Boolean(candidate.block) || !candidate.valid || !reason.trim();
  const publish = () => {
    const expectedHead = history.status.observed_head;
    if (disabled || !expectedHead || candidate.version === null) return;
    state.mutation.mutate({
      recover: false,
      command: {
        operation_id: crypto.randomUUID(),
        draft_version: candidate.version,
        expected_head: expectedHead,
        reason: reason.trim(),
      },
    });
  };
  const changeReason = (value: string) => {
    setReason(value);
    sessionStore.set(reasonKey, value);
  };
  return {
    state,
    candidate,
    busy,
    disabled,
    reason,
    changeReason,
    publish,
    expectedHead: history.status.binding.head_sha,
  };
}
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
        Вы публикуете текущую редакцию в рабочую ветку задачи. Прошлые редакции доступны для чтения.
      </p>
      <PublicationForm controller={controller} />
      <PublicationFeedback state={controller.state} />
    </section>
  );
}
function PublicationForm({ controller }: { controller: PublicationController }) {
  const { candidate, busy, reason, changeReason, expectedHead } = controller;
  return (
    <form
      className="repository-publish-form"
      onSubmit={(event) => {
        event.preventDefault();
        controller.publish();
      }}
    >
      <label>
        Кандидат на публикацию
        <input readOnly value={candidate.label} />
      </label>
      <label>
        Причина публикации
        <textarea
          required
          maxLength={4000}
          rows={3}
          placeholder="Какое решение фиксируем и зачем"
          value={reason}
          disabled={busy || candidate.published}
          onChange={(event) => changeReason(event.target.value)}
        />
      </label>
      <p className="repository-head-label">
        Ожидаемый HEAD <code>{expectedHead ?? 'Не задан'}</code>
      </p>
      {candidate.block && <p className="repository-warning">{candidate.block}</p>}
      {candidate.draft && !candidate.valid && (
        <p role="alert">Редакция не прошла структурную проверку. Исправьте её перед публикацией.</p>
      )}
      {candidate.published ? (
        <p role="status" className="repository-success">
          Черновик №{candidate.version} опубликован в рабочей ветке.
        </p>
      ) : (
        <Button type="submit" disabled={controller.disabled}>
          <Upload size={16} aria-hidden="true" />
          Опубликовать редакцию
        </Button>
      )}
    </form>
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
        <p role="status" className="repository-success">
          Подтверждена публикация №{receipt.draft_version}: <code>{receipt.commit_sha}</code>
        </p>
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
          {publicationFailure(outcome.error.code)} {outcome.diagnostic}
        </p>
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
      <code>{pending.operation_id}</code>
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
