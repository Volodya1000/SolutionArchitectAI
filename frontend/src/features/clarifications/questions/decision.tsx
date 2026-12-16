import { useClarifications } from '../../../shared/api/queries/use-clarifications';
import { RevisionProvenance } from '../../../shared/ui/content/revision-provenance';
import { DiscussButton } from '../discussion/discuss-button';
import { displayText } from '../../../shared/ui/content/display-text';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { useState } from 'react';
import { TaskLink as Link } from '../../../shared/ui/navigation/task-link';
import {
  resolutionSchema,
  type Decision,
  useClarificationApi,
} from '../../../shared/api/resources/clarifications';
import { useInvalidateClarifications } from '../../../shared/api/queries/use-clarifications';
import { Button } from '../../../shared/ui/button';
import { usePersistedCommand } from '../commands/use-persisted-command';
import { savedValue } from '../commands/saved-command';

export function HumanDecision({
  decision,
  tabbed = false,
  displayRunId,
}: {
  decision: Decision;
  tabbed?: boolean;
  displayRunId?: string;
}) {
  return (
    <article className="human-decision" id={`decision-${decision.decision_id}`} tabIndex={-1}>
      <DecisionHeading decision={decision} />
      <p className="notice">Решение архитектора не подтверждает замер или факт автоматически.</p>
      <p>{displayText(decision.text)}</p>
      <RevisionProvenance
        author={decision.revision_author}
        at={decision.revised_at}
        reason={decision.revision_reason}
      />
      <AssumptionHistory decision={decision} displayRunId={displayRunId} />
      <RefineDecisionRequirements decision={decision} runId={displayRunId ?? decision.run_id} />
      <dl className="metadata-grid">
        <dt>Первоначальный автор</dt>
        <dd>{decision.author}</dd>
        <dt>Сохранено</dt>
        <dd>
          <time dateTime={decision.created_at}>
            {new Date(decision.created_at).toLocaleString('ru-RU')}
          </time>
        </dd>
        <dt>Основание</dt>
        <dd>{displayText(decision.basis)}</dd>
        <dt>Ревизия вопроса</dt>
        <dd>{decision.question_revision}</dd>
        {decision.assumption && (
          <>
            <dt>Ответственный</dt>
            <dd>{decision.assumption.responsible}</dd>
            <dt>Условие проверки</dt>
            <dd>{displayText(decision.assumption.verification_condition)}</dd>
            <dt>Статус</dt>
            <dd>{resolutionText[decision.resolution]}</dd>
            {decision.resolution_reason && (
              <>
                <dt>Причина решения</dt>
                <dd>{displayText(decision.resolution_reason)}</dd>
              </>
            )}
          </>
        )}
      </dl>
      {decision.assumption && (
        <>
          <Link
            className="text-link"
            to={`${tabbed ? `/questions?run=${encodeURIComponent(displayRunId ?? decision.run_id)}&tab=risks` : ''}#risk-${decision.risk_id ?? ''}`}
          >
            Риск A-07
          </Link>
          <ResolutionProvenance decision={decision} />
          {decision.resolution === 'pending' && <ResolveDecision decision={decision} />}
        </>
      )}
    </article>
  );
}
function AssumptionHistory({
  decision,
  displayRunId,
}: {
  decision: Decision;
  displayRunId: string | undefined;
}) {
  return (
    <>
      {' '}
      {decision.scope && <p>Область применимости · {decision.scope}</p>}
      {decision.residual_question_id && (
        <Link
          to={`/questions?run=${displayRunId ?? decision.run_id}&question=${decision.residual_question_id}`}
        >
          Открытый остаток
        </Link>
      )}
      {!!decision.previous_revisions?.length && (
        <details>
          <summary>История редакций допущения</summary>
          {decision.previous_revisions.map((r) => (
            <p key={r.revision}>
              Редакция {r.revision} · {r.author} · {r.text} · {r.basis}
            </p>
          ))}
          <p>
            Пересмотр · {decision.revision_author} · {decision.revision_reason}
          </p>
        </details>
      )}
      {decision.kind === 'assumption' && decision.resolution === 'pending' && (
        <DiscussButton
          subject={{
            kind: 'assumption',
            run_id: displayRunId ?? decision.run_id,
            decision_id: decision.decision_id,
            revision: decision.revision,
          }}
        />
      )}
    </>
  );
}

function ResolutionProvenance({ decision }: { decision: Decision }) {
  if (!decision.resolved_author && !decision.resolved_at && !decision.resolved_by) return null;
  return (
    <>
      <p className="notice">
        Решение: {decision.resolved_author ?? 'Архитектор'}
        {decision.resolved_at && (
          <>
            {' '}
            ·{' '}
            <time dateTime={decision.resolved_at}>
              {new Date(decision.resolved_at).toLocaleString('ru-RU')}
            </time>
          </>
        )}
      </p>
      {decision.resolved_by && (
        <details>
          <summary>Технические сведения решения</summary>
          <p className="version-meta">Автор решения: {decision.resolved_by}</p>
        </details>
      )}
    </>
  );
}
const resolutionText = {
  pending: 'Подлежит верификации',
  confirmed: 'Подтверждено',
  rejected: 'Отклонено — требуется пересмотр',
} as const;
const assumptionHeadline = {
  pending: 'Принято допущение',
  confirmed: 'Допущение подтверждено',
  rejected: 'Допущение отклонено — требуется пересмотр',
} as const;
function ResolveDecision({ decision }: { decision: Decision }) {
  const { recoverDecision, resolveAssumption } = useClarificationApi();
  const { key } = useTaskScope();
  const store = savedValue(
    `resolution-draft:${decision.run_id}:${decision.decision_id}`,
    resolutionSchema.omit({ operation_id: true, expected_revision: true }),
    key,
  );
  const [draft, setDraft] = useState(
    () => store.read() ?? { reason: '', resolution: 'confirm' as const },
  );
  const { reason, resolution } = draft;
  function update(next: typeof draft) {
    setDraft(next);
    store.save(next);
  }
  const invalidate = useInvalidateClarifications();
  const state = usePersistedCommand({
    key: `resolve:${decision.run_id}:${decision.decision_id}`,
    schema: resolutionSchema,
    recover: recoverDecision,
    execute: (command) => resolveAssumption(decision.decision_id, command),
    onSuccess: async () => {
      store.clear();
      await invalidate();
    },
    onConflict: invalidate,
  });
  return (
    <form
      className="clarification-form"
      onSubmit={(event) => {
        event.preventDefault();
        state.submit({
          operation_id: crypto.randomUUID(),
          expected_revision: decision.revision,
          resolution,
          reason,
        });
      }}
    >
      <label className="field-label">
        Решение по допущению
        <select
          value={resolution}
          onChange={(event) =>
            update({ ...draft, resolution: event.target.value === 'reject' ? 'reject' : 'confirm' })
          }
        >
          <option value="confirm">Подтвердить</option>
          <option value="reject">Отклонить</option>
        </select>
      </label>
      <label className="field-label">
        Причина решения
        <textarea
          required
          value={reason}
          onChange={(event) => update({ ...draft, reason: event.target.value })}
        />
      </label>
      <Button
        disabled={state.mutation.isPending || state.recovery.isFetching || state.recovery.isError}
      >
        {state.pending ? 'Повторить решение' : 'Сохранить решение'}
      </Button>
      {state.mutation.isError && <p role="alert">{state.mutation.error.message}</p>}
      {state.recovery.isError && (
        <Button
          type="button"
          onClick={() => {
            void state.recovery.refetch();
          }}
        >
          Проверить операцию
        </Button>
      )}
    </form>
  );
}

function DecisionHeading({ decision }: { decision: Decision }) {
  return (
    <>
      <strong>
        {decision.kind === 'assumption'
          ? assumptionHeadline[decision.resolution]
          : 'Ответ сохранён'}
      </strong>
      {decision.kind === 'answer' && <p>Добавил архитектор</p>}
    </>
  );
}

function RefineDecisionRequirements({ decision, runId }: { decision: Decision; runId: string }) {
  const state = useClarifications(runId);
  const question = state.data?.questions.find((item) => item.id === decision.question_id);
  if (decision.resolution === 'rejected') return null;
  return (
    <div>
      {question?.requirement_ids.map((id) => (
        <section key={id}>
          <p>Обсудить редакцию связанного требования</p>
          <DiscussButton
            label="Обсудить редакцию требования"
            subject={{ kind: 'requirement', run_id: runId, requirement_id: id }}
          />
        </section>
      ))}
    </div>
  );
}
