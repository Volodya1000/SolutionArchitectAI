import { questionable } from '../../../shared/ui/content/answer-quality';
import { useLocation } from 'react-router';
import { z } from 'zod';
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
function showEmpty(current: boolean, text: string, pending: boolean) {
  return current && !text.trim() && !pending;
}
function submissionAllowed(current: boolean, text: string, pending: boolean) {
  return pending || (current && text.trim().length > 0);
}
const transferSchema = z.object({
  manualAnswer: z.object({
    id: z.string(),
    run: z.string(),
    revision: z.number(),
    text: z.string().max(8000),
    assumption: z.boolean(),
  }),
});
function useIncomingAnswer(question: Question, runId: string) {
  const incoming = transferSchema.safeParse(useLocation().state).data?.manualAnswer;
  return incoming &&
    incoming.id === question.id &&
    incoming.revision === question.revision &&
    incoming.run === runId
    ? incoming
    : null;
}
function incomingDraft(
  question: Question,
  sources: AnswerDraft['source_versions'],
  incoming: ReturnType<typeof useIncomingAnswer>,
): AnswerDraft {
  const pinned = pinDraft(question, sources);
  if (!incoming) return pinned;
  return {
    ...pinned,
    text: incoming.text,
    kind: incoming.assumption && !requiresFactualResolution(question) ? 'assumption' : 'answer',
  };
}
type AnswerState = ReturnType<typeof usePersistedCommand<AnswerCommand, Decision>>;

function submitLabel(state: AnswerState, assumption: boolean, warned: boolean) {
  if (state.mutation.isPending) return 'Сохраняем ответ…';
  if (state.recovery.isFetching) return 'Проверяем сохранение…';
  if (state.pending) return 'Повторить сохранённый ответ';
  if (assumption) return 'Принять допущение';
  return warned ? 'Всё равно сохранить ответ' : 'Сохранить ответ';
}
function verifyDraft(draft: AnswerDraft, blocking: boolean, assumption: boolean) {
  return blocking && !assumption && questionable(draft.text);
}
function DraftNotice({
  incoming,
  draft,
  warned,
  empty,
}: {
  incoming: ReturnType<typeof useIncomingAnswer>;
  draft: AnswerDraft;
  warned: boolean;
  empty: boolean;
}) {
  if (warned)
    return (
      <p role="alert">
        Похоже, решение ещё не принято. Сохранение закроет вопрос и передаст этот текст в
        проектирование. Уточните ответ или оставьте вопрос открытым.
      </p>
    );
  if (empty) return <p className="notice">Введите решение, чтобы сохранить ответ.</p>;
  if (!incoming) return null;
  return (
    <p className="notice">
      {draft.text === incoming.text
        ? 'Текст из обсуждения. Проверьте его перед сохранением.'
        : 'Открыт ваш черновик. Перенос из обсуждения не заменяет введённый текст.'}
    </p>
  );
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
  const incoming = useIncomingAnswer(question, runId);
  const [draft, setDraft] = useState(
    () => store.read() ?? incomingDraft(question, sourceVersions, incoming),
  );
  const [warned, warn] = useState(false);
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
    warn(false);
    setDraft(next);
    store.save(next);
  }
  const disabled = state.mutation.isPending || state.recovery.isFetching || state.recovery.isError;
  function submit() {
    if (!state.pending && !current) return;
    if (!state.pending && !warned && verifyDraft(draft, question.blocking, assumption)) {
      warn(true);
      return;
    }
    state.submit(answerCommand(draft, question, assumption));
  }
  function answerCommand(
    draft: AnswerDraft,
    question: Question,
    assumption: boolean,
  ): AnswerCommand {
    return {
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
    };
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
        disabled={!current || state.mutation.isPending}
      />
      <DraftNotice
        incoming={incoming}
        draft={draft}
        warned={warned}
        empty={showEmpty(current, draft.text, Boolean(state.pending))}
      />
      <Button
        disabled={disabled || !submissionAllowed(current, draft.text, Boolean(state.pending))}
      >
        {submitLabel(state, assumption, warned)}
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
  state: AnswerState;
  recoveredEarlierRevision: boolean;
}) {
  return (
    <>
      {state.pending && !state.mutation.isPending && !state.recovery.isFetching && (
        <p className="notice">
          Результат сохранения пока неизвестен. При повторе отправим исходный ответ для той же
          редакции вопроса. Изменения в поле ответа в повтор не войдут.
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
