import type { Refinement } from '../../../shared/api/resources/requirement-refinements';
import { DiscussionFields } from '../discussion/discussion-fields';
import {
  chosenAddendum,
  discussionDraft,
  sameModel,
  storeDiscussion,
  useDiscussionAddenda,
} from '../discussion/discussion-draft';
import type { ProposalChoices } from '../../../shared/api/resources/proposals';
import type { ProposalDraft, DraftFields } from './proposal-draft';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import {
  proposalChoices,
  proposalError,
  type ProposalView,
} from '../../../shared/api/resources/proposals';
import { taskKeys } from '../../../shared/api/queries/query-keys';
import type { SketchView } from '../../../shared/api/resources/sketches';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { Button } from '../../../shared/ui/button';
import { FormFields } from '../../../shared/ui/forms/form-fields';
import { useProposalCommand } from '../hooks/use-proposal-command';
import {
  contextDraftSuffix,
  initialDraft,
  proposalDraftKey,
  type ProposalContext,
} from './proposal-draft';
import { ProposalChoiceFields, ProposalRequest, ProposalSketchChoice } from './proposal-fields';
import { ProposalSubmit } from './proposal-submit';
type FormProps = {
  refinement?: Refinement;
  stale?: boolean;
  taskId: string;
  chatId: string;
  parent?: ProposalView;
  context?: ProposalContext | undefined;
  sourceSketch?: SketchView;
};

function useProposalDraft({
  taskId,
  chatId,
  parent,
  context,
  sourceSketch,
  refinement,
}: FormProps) {
  const { key: scopeKey } = useTaskScope();
  const suffix = refinement ? 'discussion:' + refinement.id : undefined;
  const key =
    proposalDraftKey(taskId, chatId, parent, sourceSketch) +
    (suffix ?? contextDraftSuffix(context));
  const sourceSketchId = sourceSketch?.sketch_id;
  const [draft, update] = useState<ProposalDraft>(() => {
    const approved = refinement ?? parent?.discussion?.refinement;
    const initial = initialDraft(key, parent, context, sourceSketch);
    return approved ? { ...initial, ...discussionDraft(key, approved, parent) } : initial;
  });
  const lists = useDiscussionAddenda(refinement);
  const command = useProposalCommand(taskId, chatId, parent?.proposal_id, sourceSketchId ?? suffix);
  const choices = useQuery({
    queryKey: taskKeys(scopeKey).proposalChoices(key),
    queryFn: () => proposalChoices(taskId, chatId),
    refetchOnWindowFocus: false,
    retry: false,
  });
  function setDraft(next: ProposalDraft) {
    update(storeDiscussion(key, next, choices.data));
  }
  return { command, key, draft, setDraft, lists, choices, sourceSketchId };
}

export function ProposalForm(props: FormProps) {
  const { refinement, parent, taskId, context, stale } = props;
  const { command, key, draft, setDraft, lists, choices, sourceSketchId } = useProposalDraft(props);
  const blocked = command.mutation.isPending || Boolean(command.pending);
  return (
    <div className="proposal-form">
      <FormFields
        disabled={blocked}
        legend={parent ? 'Исправление отдельным предложением' : 'Основание и запрос изменения'}
      >
        {refinement && (
          <DiscussionFields
            refinement={refinement}
            draft={draft}
            setDraft={setDraft}
            lists={lists}
          />
        )}
        <ProposalRequest
          draft={draft}
          setDraft={setDraft}
          storageKey={key}
          revising={Boolean(parent)}
        />
        <ProposalSketchChoice parent={parent} draft={draft} setDraft={setDraft} storageKey={key} />
        {choices.isSuccess && (
          <ProposalBasis
            {...{ draft, setDraft, command, parent, context, sourceSketchId, taskId }}
            choices={choices.data}
            refreshing={
              choices.isFetching || stale || unavailableAddendum(draft, lists, refinement)
            }
          />
        )}
      </FormFields>
      {choices.isPending && <p role="status">Загружаем основания…</p>}
      {choices.isError && <p role="alert">{proposalError(choices.error)}</p>}
      <Button
        variant="ghost"
        disabled={blocked || choices.isFetching}
        onClick={() => {
          setDraft({ ...draft, confirmed: null });
          void choices.refetch();
        }}
      >
        Обновить основания
      </Button>
      <ProposalCommandStatus command={command} taskId={taskId} />
    </div>
  );
}

function ProposalCommandStatus({
  command,
  taskId,
}: {
  command: ReturnType<typeof useProposalCommand>;
  taskId: string;
}) {
  return (
    <>
      {command.mutation.isError && <p role="alert">{proposalError(command.mutation.error)}</p>}
      {command.pending && !command.mutation.isPending && (
        <div className="notice">
          <p>
            Исход отправки не подтверждён. Сохранён исходный запрос: {command.pending.request_text}
          </p>
          <Button
            onClick={() => {
              if (command.pending) command.mutation.mutate(command.pending);
            }}
          >
            Проверить / повторить предложение
          </Button>
        </div>
      )}
      {command.mutation.isSuccess && (
        <p role="status">
          Предложение сохранено в истории чата.{' '}
          <a href={`/tasks/${taskId}/proposals/${command.mutation.data.proposal_id}`}>
            Открыть предложение
          </a>
        </p>
      )}
    </>
  );
}

function unavailableAddendum(
  draft: ProposalDraft,
  lists: ReturnType<typeof useDiscussionAddenda>,
  refinement: Refinement | undefined,
) {
  if (!refinement || !draft.discussion?.addendum_id) return false;
  return Boolean(lists.failure || !chosenAddendum(lists.options, draft.discussion));
}

function ProposalBasis({
  draft,
  setDraft,
  choices,
  taskId,
  ...submission
}: DraftFields & {
  choices: ProposalChoices;
  taskId: string;
  parent: ProposalView | undefined;
  context: ProposalContext | undefined;
  sourceSketchId: string | undefined;
  refreshing: boolean;
  command: ReturnType<typeof useProposalCommand>;
}) {
  if (!sameModel(draft.base, choices))
    return (
      <div role="alert">
        <p>
          База изменилась. Выбран черновик №{draft.base?.base_version}. Текущий черновик №
          {choices.base_version}. Проверьте версии и Git перед повторной подготовкой.
        </p>
        {submission.parent ? (
          <p>Подготовьте новое предложение из согласованной редакции в исходном обсуждении.</p>
        ) : (
          <Button onClick={() => setDraft({ ...draft, base: undefined, confirmed: null })}>
            Перейти к текущему черновику
          </Button>
        )}
      </div>
    );
  return (
    <>
      {draft.discussion &&
        !choices.requirements.some((item) => item.id === draft.requirementId) && (
          <p role="alert">
            Требования нет в выбранном черновике. Проверьте, что в него принят нужный анализ.
          </p>
        )}
      <ProposalChoiceFields {...{ choices, draft, setDraft, taskId }} />
      <ProposalSubmit {...{ choices, draft, ...submission }} />
    </>
  );
}
