import { CurrentAnswerFields } from './answer-fields';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { useState } from 'react';
import {
  answerSchema,
  type AnswerCommand,
  type Decision,
  type Question,
  useClarificationApi,
} from '../../../shared/api/resources/clarifications';
import { useInvalidateClarifications } from '../../../shared/api/queries/use-clarifications';
import { Button } from '../../../shared/ui/button';
import { savedValue } from '../commands/saved-command';
import { usePersistedCommand } from '../commands/use-persisted-command';
import { draftIsCurrent, draftSchema, pinDraft, type AnswerDraft } from './answer-draft';
import { StaleDraft } from './stale-draft';
function canSubmitAnswer(current: boolean, text: string) {
  return current && text.trim().length > 0;
}
export function AnswerForm({
  runId,
  question,
  sourceVersions,
}: {
  runId: string;
  question: Question;
  sourceVersions: { version_id: string; sha256: string }[];
}) {
  const { answerQuestion, recoverDecision } = useClarificationApi();
  const { key } = useTaskScope();
  const store = savedValue(`draft:${runId}:${question.id}`, draftSchema, key);
  const factualResolution = requiresFactualResolution(question);
  const [draft, setDraft] = useState(() => store.read() ?? pinDraft(question, sourceVersions));
  const assumption = !factualResolution && draft.kind === 'assumption';
  const current = draftIsCurrent(draft, question, sourceVersions);
  const [recoveredEarlierRevision, setRecoveredEarlierRevision] = useState(false);
  const invalidate = useInvalidateClarifications();
  const state = usePersistedCommand({
    key: `answer:${runId}:${question.id}`,
    schema: answerSchema,
    recover: recoverDecision,
    execute: (command) => answerQuestion(runId, question.id, command),
    onSuccess: async (result) => {
      const earlierRevision = result.question_revision < question.revision;
      setRecoveredEarlierRevision(earlierRevision);
      if (!earlierRevision) store.clear();
      await invalidate();
    },
    onConflict: invalidate,
  });
  function update(next: AnswerDraft) {
    setDraft(next);
    store.save(next);
  }
  const disabled = state.mutation.isPending || state.recovery.isFetching || state.recovery.isError;
  function submit() {
    if (!state.pending && !current) return;
    state.submit({
      operation_id: crypto.randomUUID(),
      expected_question_revision: draft.question_revision ?? question.revision,
      source_versions: draft.source_versions,
      kind: assumption ? 'assumption' : 'answer',
      text: draft.text.trim(),
      basis:
        draft.basis.trim() ||
        (assumption
          ? 'Рабочее допущение без отдельного обоснования'
          : 'Ответ архитектора без отдельного обоснования'),
      assumption: assumption
        ? {
            responsible: draft.responsible,
            verification_condition: draft.verification_condition,
            consequences: draft.consequences,
            mitigation: draft.mitigation,
          }
        : null,
    });
  }
  return (
    <form
      aria-label={`Ответ на уточнение: ${question.text}`}
      className="clarification-form"
      noValidate={state.pending !== null}
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      {!current && (
        <StaleDraft
          draft={draft}
          question={question}
          disabled={disabled || state.pending !== null}
          transfer={() => update(pinDraft(question, sourceVersions, draft))}
        />
      )}
      <CurrentAnswerFields
        factualResolution={factualResolution}
        draft={draft}
        update={update}
        disabled={!current}
      />
      <Button
        disabled={disabled || (!canSubmitAnswer(current, draft.text) && state.pending === null)}
      >
        {state.pending
          ? 'Повторить сохранённый ответ'
          : assumption
            ? 'Принять допущение'
            : 'Сохранить ответ'}
      </Button>
      <AnswerStatus state={state} recoveredEarlierRevision={recoveredEarlierRevision} />
    </form>
  );
}

function requiresFactualResolution(question: Question) {
  return Boolean(question.mandatory_conflict) && !question.mandatory_conflict_resolved;
}

function AnswerStatus({
  state,
  recoveredEarlierRevision,
}: {
  state: ReturnType<typeof usePersistedCommand<AnswerCommand, Decision>>;
  recoveredEarlierRevision: boolean;
}) {
  return (
    <>
      {state.pending && (
        <p className="notice">
          Сохраняется исходная команда и её ревизия. Текущий ввод не меняет повтор.
        </p>
      )}
      {recoveredEarlierRevision && (
        <p className="notice" role="status">
          Восстановлено решение прежней ревизии. Ответ для текущей ревизии ещё не сохранён.
        </p>
      )}
      {state.mutation.isError && (
        <p className="notice error-text" role="alert">
          {state.mutation.error.message}
        </p>
      )}
      {state.recovery.isError && (
        <p role="alert">
          Проверка результата недоступна.{' '}
          <Button
            type="button"
            onClick={() => {
              void state.recovery.refetch();
            }}
          >
            Проверить операцию
          </Button>
        </p>
      )}
    </>
  );
}
