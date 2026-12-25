import { useEffect, useRef } from 'react';
import { questionable } from '../../shared/ui/content/answer-quality';
import { useQuery } from '@tanstack/react-query';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { type DraftView } from '../../shared/api/resources/architecture-entry';
import { proposalChoices, proposalError } from '../../shared/api/resources/proposals';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { launchLabel } from './launch-label';
import { useFirstCommand } from './hooks/use-proposal-command';

function isCurrent(
  pins: Awaited<ReturnType<typeof proposalChoices>> | undefined,
  draft: DraftView,
) {
  return pins?.base_version === draft.version;
}
export function FirstLaunch({
  draft,
  chatId,
  launch,
}: {
  draft: DraftView;
  chatId: string;
  launch: boolean;
}) {
  const scope = useTaskScope();
  const command = useFirstCommand(chatId);
  const choices = useQuery({
    queryKey: taskKeys(scope.key).proposalChoices(
      'initial:' + chatId + ':' + String(draft.version),
    ),
    queryFn: () => proposalChoices(scope.taskId, chatId),
    retry: false,
  });
  const analysis = draft.model?.analysis;
  const pins = choices.data;
  const current = isCurrent(pins, draft);
  const busy = [command.mutation.isPending, choices.isFetching].some(Boolean);
  const launched = useRef(false);
  const start = () => {
    if (!pins || !analysis) return;
    command.mutation.mutate({
      operation_id: crypto.randomUUID(),
      design_scope: 'initial_architecture',
      expected_version: draft.version,
      expected_digest: pins.base_digest,
      expected_base_head: pins.base_head,
      expected_observed_head: pins.observed_head,
      analysis_digest: analysis.digest,
      confirm_evidence: true,
      replace_existing: Boolean(draft.model?.objects.length),
      selection: null,
    });
  };
  useEffect(() => {
    if (
      !launch ||
      launched.current ||
      busy ||
      command.pending ||
      !command.mutation.isIdle ||
      !choices.isSuccess ||
      !current
    )
      return;
    launched.current = true;
    start();
  });
  if (!analysis) return null;
  return (
    <div className="proposal-form">
      <FirstDesignContext draft={draft} />
      {choices.isFetching && <p role="status">Сверяем принятый анализ с рабочей веткой…</p>}
      {choices.isError && (
        <div role="alert">
          <p>{proposalError(choices.error)}</p>
          <TaskLink to="/repository">Проверить рабочую ветку</TaskLink>{' '}
          <Button variant="ghost" onClick={() => void choices.refetch()}>
            Повторить проверку
          </Button>
        </div>
      )}
      {pins && !current && (
        <p role="alert">
          Черновик изменился.{' '}
          <Button onClick={() => window.location.reload()}>Загрузить актуальную версию</Button>
        </p>
      )}
      {current && !command.pending && (
        <Button disabled={busy} onClick={start}>
          {launchLabel(draft)}
        </Button>
      )}
      <FirstOutcome command={command} />
    </div>
  );
}

export function FirstDesignContext({ draft }: { draft: DraftView }) {
  const analysis = draft.model?.analysis;
  if (!analysis) return null;
  return (
    <>
      {analysis.answers
        .filter(
          (a) =>
            a.resolution !== 'rejected' &&
            analysis.questions.some(
              (q) =>
                q.id === a.question_id && q.revision === a.question_revision && q.status !== 'open',
            ),
        )
        .map((a) => (
          <p key={a.operation_id}>
            <strong>{a.assumption ? 'Допущение' : 'Ответ архитектора'}</strong> · {a.text}
            {!a.assumption && questionable(a.text) && (
              <strong role="alert">
                {' '}
                Похоже, решение отложено. Проект будет учитывать этот текст как ответ. Чтобы
                заменить его, начните новый анализ документа без прежних ответов.
              </strong>
            )}
            {a.scope && <> · Область: {a.scope}</>}
          </p>
        ))}
      {analysis.risks
        .filter((r) => r.status === 'open')
        .map((r) => (
          <p key={r.id}>
            Риск · {r.consequences} {r.mitigation}
          </p>
        ))}
    </>
  );
}

export function FirstOutcome({ command }: { command: ReturnType<typeof useFirstCommand> }) {
  const { mutation, pending } = command;
  return (
    <>
      {mutation.isPending && <p role="status">Проверяем основу и состав…</p>}
      {mutation.isError && <p role="alert">{proposalError(mutation.error)}</p>}
      {pending && !mutation.isPending && (
        <div className="notice">
          <p>
            Сервер ещё не подтвердил запуск. Проверка использует прежний запрос и его номер, чтобы
            избежать повторного создания предложения.
          </p>
          <Button onClick={() => mutation.mutate(pending)}>
            Проверить / повторить запрос проекта
          </Button>
        </div>
      )}
      {mutation.isSuccess && (
        <TaskLink to={'/proposals/' + mutation.data.proposal_id}>Открыть проект</TaskLink>
      )}
    </>
  );
}
