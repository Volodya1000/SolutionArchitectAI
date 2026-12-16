import { useQuery, type UseQueryResult } from '@tanstack/react-query';
import { useState } from 'react';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import {
  publicationBlock,
  publicationError,
  publicationFailure,
  publicationReceipt,
  terminalPublication,
  type ArchitectureStatus,
} from '../../../shared/api/resources/publications';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { architectureStatusOptions } from '../../../shared/api/queries/workspace-queries';
import { sessionStore } from '../../../shared/storage/session-storage';
import { Button } from '../../../shared/ui/button';
import { PinnedDiagramAction } from '../../diagrams';
import { useProposalPublication } from '../hooks/use-proposal-publication';

export function ProposalPublication({
  taskId,
  proposal,
}: {
  taskId: string;
  proposal: ProposalView;
}) {
  if (proposal.accepted_version === null || !proposal.accepted_digest) return null;
  return (
    <AcceptedPublication
      taskId={taskId}
      proposal={proposal}
      version={proposal.accepted_version}
      digest={proposal.accepted_digest}
    />
  );
}

type PublicationState = ReturnType<typeof useProposalPublication>;

function AcceptedPublication({
  taskId,
  proposal,
  version,
  digest,
}: {
  taskId: string;
  proposal: ProposalView;
  version: number;
  digest: string;
}) {
  const scope = useTaskScope();
  const scopeKey = scope.key;
  const state = useProposalPublication(taskId, proposal.proposal_id, digest);
  const status = useQuery({
    ...architectureStatusOptions(scopeKey, taskId),
    retry: false,
  });
  const { publishedHead, hasRecord, publishedDigest } = publicationRecord(
    publicationReceipt(state.outcome),
    status.data,
    version,
  );
  return (
    <section
      className="proposal-publication"
      aria-label={`Публикация принятого черновика №${String(version)}`}
    >
      <AcceptedReceipt version={version} pending={Boolean(state.pending)} />
      <h4>Публикация черновика №{version}</h4>
      <a href={scope.href('/repository#publication')}>Публикации и история задачи</a>
      {!hasRecord && (
        <p>
          Публикуется только принятый черновик №{version}. Принятие предложения сохраняет черновик;
          публикация создаёт Git commit отдельной командой.
        </p>
      )}
      <PublicationStatus status={status} />
      {!hasRecord && !status.isError && (
        <PublicationForm
          taskId={taskId}
          proposalId={proposal.proposal_id}
          version={version}
          status={status.data}
          state={state}
        />
      )}
      <PublicationOperationStatus state={state} />
      {hasRecord && <PublicationVerification {...{ state, status, version, publishedHead }} />}
      <PublicationDigests
        acceptedDigest={digest}
        publishedDigest={publishedDigest}
        publishedHead={publishedHead}
        version={version}
      />
      {!proposal.first_design && (
        <PinnedDiagramAction
          taskId={taskId}
          chatId={proposal.chat_id}
          viewId={proposal.view_id}
          source={{ kind: 'git', sha: proposal.observed_head }}
          label="Показать схему до изменения"
        />
      )}
      <PinnedDiagramAction
        taskId={taskId}
        chatId={proposal.chat_id}
        viewId={proposal.view_id}
        source={{ kind: 'draft', version, digest }}
        label="Показать принятую схему"
      />
      {publishedHead && (
        <PinnedDiagramAction
          taskId={taskId}
          chatId={proposal.chat_id}
          viewId={proposal.view_id}
          source={{ kind: 'git', sha: publishedHead }}
          label="Показать опубликованную схему"
        />
      )}
    </section>
  );
}

function PublicationDigests({
  acceptedDigest,
  publishedDigest,
  publishedHead,
  version,
}: {
  acceptedDigest: string;
  publishedDigest: string | null;
  publishedHead: string | null;
  version: number;
}) {
  return (
    <>
      {publishedDigest && (
        <p>
          Опубликованный снимок дополнен результатами проверки источников и структуры. Принятый
          черновик №{version} остаётся неизменным.
        </p>
      )}
      <details className="proposal-technical">
        <summary>Технические сведения публикации</summary>
        {publishedHead && <p>Git commit: {publishedHead}</p>}
        <p>Digest принятого черновика: {acceptedDigest}</p>
        {publishedDigest && <p>Digest опубликованного снимка: {publishedDigest}</p>}
      </details>
    </>
  );
}

function publicationRecord(
  receipt: ReturnType<typeof publicationReceipt>,
  status: ArchitectureStatus | undefined,
  version: number,
) {
  const recorded = status?.published_draft_version === version;
  const publishedHead = receipt?.commit_sha ?? (recorded ? status.published_head : null);
  return {
    publishedHead,
    hasRecord: recorded || Boolean(receipt),
    publishedDigest: receipt?.model_digest ?? null,
  };
}
function PublicationVerification({
  state,
  status,
  version,
  publishedHead,
}: {
  state: PublicationState;
  status: UseQueryResult<ArchitectureStatus>;
  version: number;
  publishedHead: string | null;
}) {
  if (state.pending || status.isFetching) return <p role="status">Сверяем публикацию с Git…</p>;
  if (
    status.isSuccess &&
    verifiedHead(status.data, version, publishedHead) &&
    !needsReconciliation(state.outcome)
  )
    return <p role="status">Черновик №{version} опубликован.</p>;
  return (
    <p role="alert">
      Требуется сверка публикации с Git. Сохранённые сведения о публикации черновика №{version} не
      подтверждают текущее состояние ветки. Повторная публикация недоступна.
    </p>
  );
}

function verifiedHead(status: ArchitectureStatus, version: number, head: string | null) {
  return (
    Boolean(head) &&
    status.observed_head === head &&
    status.binding.head_sha === head &&
    status.binding.git_state === 'ready' &&
    status.published_draft_version === version &&
    status.published_head === head
  );
}

function needsReconciliation(outcome: PublicationState['outcome']) {
  return (
    outcome && 'recovery_status' in outcome && outcome.recovery_status === 'reconciliation_required'
  );
}

function PublicationStatus({ status }: { status: UseQueryResult<ArchitectureStatus> }) {
  return (
    <>
      {status.isPending && <p role="status">Проверяем состояние архитектуры…</p>}
      {status.isError && <p role="alert">{publicationError(status.error)}</p>}
      {status.data && (
        <details className="proposal-technical">
          <summary>Основание публикации</summary>
          <p>Текущий Git HEAD: {status.data.observed_head ?? 'не задан'}</p>
        </details>
      )}
      <Button
        variant="ghost"
        disabled={status.isFetching}
        onClick={() => {
          void status.refetch();
        }}
      >
        Обновить состояние публикации
      </Button>
    </>
  );
}

function PublicationForm({
  taskId,
  proposalId,
  version,
  status,
  state,
}: {
  taskId: string;
  proposalId: string;
  version: number;
  status: ArchitectureStatus | undefined;
  state: PublicationState;
}) {
  const key = `proposal-publication-reason:${taskId}:${proposalId}`;
  const [reason, setReason] = useState(() => sessionStore.get(key) ?? '');
  const block = status ? publicationBlock(status, version) : 'Проверяем состояние архитектуры.';
  const busy = state.mutation.isPending || Boolean(state.pending);
  const disabled = busy || Boolean(block) || !reason.trim();
  const publish = () => {
    if (!status?.observed_head) return;
    state.mutation.mutate({
      recover: false,
      command: {
        operation_id: crypto.randomUUID(),
        draft_version: version,
        expected_head: status.observed_head,
        reason: reason.trim(),
      },
    });
  };
  return (
    <div className="proposal-form">
      {status && block && <p className="notice">{block}</p>}
      <label>
        Причина публикации
        <textarea
          value={reason}
          disabled={busy}
          onChange={(event) => {
            setReason(event.target.value);
            sessionStore.set(key, event.target.value);
          }}
        />
      </label>
      <Button disabled={disabled} onClick={publish}>
        Опубликовать черновик №{version}
      </Button>
    </div>
  );
}

function PublicationOperationStatus({ state }: { state: PublicationState }) {
  const terminal = state.outcome && terminalPublication(state.outcome);
  const error = state.mutation.error ?? state.operation.error;
  return (
    <>
      {error && !terminal && <p role="alert">{publicationError(error)}</p>}
      {state.mutation.isPending && <p role="status">Проверяем и отправляем публикацию…</p>}
      {state.outcome && <PublicationOutcome outcome={state.outcome} />}
      {state.pending && (
        <div className="notice">
          <p>
            Сохранена команда публикации черновика №{state.pending.draft_version}. До подтверждения
            результата используется тот же идентификатор операции.
          </p>
          <Button
            disabled={state.mutation.isPending || state.operation.isFetching}
            onClick={() => {
              if (state.pending) state.mutation.mutate({ command: state.pending, recover: true });
            }}
          >
            Проверить / повторить публикацию
          </Button>
        </div>
      )}
    </>
  );
}

function PublicationOutcome({ outcome }: { outcome: NonNullable<PublicationState['outcome']> }) {
  if (!('outcome' in outcome)) return null;
  if (outcome.outcome === 'pending')
    return (
      <p role="status">
        {outcome.recovery_status === 'reconciliation_required'
          ? 'Для завершения публикации требуется сверка состояния Git.'
          : 'Публикация ещё выполняется.'}
      </p>
    );
  if (outcome.error) return <p role="alert">{publicationFailure(outcome.error.code)}</p>;
  return null;
}

function AcceptedReceipt({ version, pending }: { version: number; pending: boolean }) {
  return (
    <p role="status">
      Черновик №{version} сохранён. {pending && 'Исход публикации в Git проверяется.'}
    </p>
  );
}
