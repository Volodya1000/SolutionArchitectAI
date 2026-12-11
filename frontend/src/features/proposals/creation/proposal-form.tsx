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
export function ProposalForm({
  taskId,
  chatId,
  parent,
  context,
  sourceSketch,
}: {
  taskId: string;
  chatId: string;
  parent?: ProposalView;
  context?: ProposalContext | undefined;
  sourceSketch?: SketchView;
}) {
  const { key: scopeKey } = useTaskScope();
  const key = `${proposalDraftKey(taskId, chatId, parent, sourceSketch)}${contextDraftSuffix(context)}`;
  const sourceSketchId = sourceSketch?.sketch_id;
  const [draft, setDraft] = useState(() => initialDraft(key, parent, context, sourceSketch));
  const command = useProposalCommand(taskId, chatId, parent?.proposal_id, sourceSketchId);
  const choices = useQuery({
    queryKey: taskKeys(scopeKey).proposalChoices(key),
    queryFn: () => proposalChoices(taskId, chatId),
    refetchOnWindowFocus: false,
    retry: false,
  });
  const blocked = command.mutation.isPending || Boolean(command.pending);
  return (
    <div className="proposal-form">
      <FormFields
        disabled={blocked}
        legend={parent ? 'Исправление отдельным предложением' : 'Основание и запрос изменения'}
      >
        <ProposalRequest
          draft={draft}
          setDraft={setDraft}
          storageKey={key}
          revising={Boolean(parent)}
        />
        <ProposalSketchChoice parent={parent} draft={draft} setDraft={setDraft} storageKey={key} />
        {choices.isSuccess && (
          <>
            <ProposalChoiceFields
              choices={choices.data}
              draft={draft}
              setDraft={setDraft}
              taskId={taskId}
              context={context}
              evidenceLabel={parent ? 'Основание исправления' : 'Основание нового предложения'}
            />
            <ProposalSubmit
              choices={choices.data}
              draft={draft}
              parent={parent}
              command={command}
              refreshing={choices.isFetching}
              context={context}
              sourceSketchId={sourceSketchId}
            />
          </>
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

export function ProposalRecovery({ taskId, parent }: { taskId: string; parent: ProposalView }) {
  const command = useProposalCommand(taskId, parent.chat_id, parent.proposal_id);
  return (
    <div className="notice">
      {command.pending && (
        <p>
          Исходный запрос относится к черновику №{command.pending.expected_version}. Повтор
          сохраняет его основание.
        </p>
      )}
      <ProposalCommandStatus command={command} taskId={taskId} />
    </div>
  );
}
