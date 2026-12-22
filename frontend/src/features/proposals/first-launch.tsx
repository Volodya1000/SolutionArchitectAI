import { questionable } from '../../shared/ui/content/answer-quality';
import { useQuery } from '@tanstack/react-query';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { type DraftView } from '../../shared/api/resources/architecture-entry';
import { proposalChoices, proposalError } from '../../shared/api/resources/proposals';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { useFirstCommand } from './hooks/use-proposal-command';

function isCurrent(
  pins: Awaited<ReturnType<typeof proposalChoices>> | undefined,
  draft: DraftView,
) {
  return pins?.base_version === draft.version;
}
export function FirstLaunch({ draft, chatId }: { draft: DraftView; chatId: string }) {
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
  if (!analysis) return null;
  const pins = choices.data;
  const current = isCurrent(pins, draft);
  const busy = [command.mutation.isPending, choices.isFetching].some(Boolean);
  const start = () => {
    if (!pins) return;
    command.mutation.mutate({
      operation_id: crypto.randomUUID(),
      design_scope: 'initial_architecture',
      expected_version: draft.version,
      expected_digest: pins.base_digest,
      expected_base_head: pins.base_head,
      expected_observed_head: pins.observed_head,
      analysis_digest: analysis.digest,
      confirm_evidence: true,
      selection: null,
    });
  };
  return (
    <div className="proposal-form">
      <p>
        Требований в проекте · {analysis.requirement_refs.length}. Предложение не изменит черновик №
        {draft.version} до вашего подтверждения.
      </p>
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
      {pins && (
        <details>
          <summary>Требования и исходные цитаты</summary>
          {pins.requirements.map((r) => (
            <div className="proposal-evidence" key={r.id}>
              <p>{r.title}</p>
              {r.sources.map((s) => (
                <p key={s.id}>
                  {s.quote}{' '}
                  {s.view_url && (
                    <TaskLink target="_blank" rel="noreferrer" to={s.view_url}>
                      {s.locator}
                    </TaskLink>
                  )}
                </p>
              ))}
            </div>
          ))}
        </details>
      )}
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
          Предложить первый проект
        </Button>
      )}
      <FirstOutcome command={command} />
    </div>
  );
}

export function FirstOutcome({ command }: { command: ReturnType<typeof useFirstCommand> }) {
  const { mutation, pending } = command;
  return (
    <>
      {mutation.isPending && <p role="status">Проверяем основу и состав…</p>}
      {mutation.isError && <p role="alert">{proposalError(mutation.error)}</p>}
      {pending && !mutation.isPending && (
        <Button onClick={() => mutation.mutate(pending)}>
          Проверить / повторить запрос проекта
        </Button>
      )}
      {mutation.isSuccess && (
        <TaskLink to={'/proposals/' + mutation.data.proposal_id}>Открыть проект</TaskLink>
      )}
    </>
  );
}
