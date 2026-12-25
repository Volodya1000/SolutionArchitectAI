import { useMutation, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';
import { commandOutcomeUnknown } from '../../shared/api/errors/command-errors';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { openDesignDiscussion } from '../../shared/api/resources/design-discussion';
import type {
  InteractionRow,
  ModelInteractions,
} from '../../shared/api/resources/model-interactions';
import {
  dialogueSchema,
  proposalChoices,
  proposalError,
  startProposal,
  type StartDialogue,
} from '../../shared/api/resources/proposals';
import { useTaskNavigate, useTaskScope } from '../../shared/api/scope/task-context';
import { useCommandMutation } from '../../shared/hooks/use-command-mutation';

const editSchema = z.object({ chatId: z.string(), command: dialogueSchema });
type Edit = z.infer<typeof editSchema>;
export type Settings = NonNullable<StartDialogue['connection_edit']>;
export type Draft = Extract<ModelInteractions['source'], { kind: 'draft' }>;
export type ConnectionTarget = { source: Draft; row: InteractionRow; viewId: string };

export function useConnectionEdit({ source, row, viewId }: ConnectionTarget) {
  const scope = useTaskScope();
  const navigate = useTaskNavigate();
  const client = useQueryClient();
  const keys = taskKeys(scope.key);
  const { mutation, pending } = useCommandMutation({
    key: ['connection', scope.taskId, source.digest, row.id].join(':'),
    schema: editSchema,
    outcomeUnknown: commandOutcomeUnknown,
    execute: ({ chatId, command }: Edit) => startProposal(scope.taskId, chatId, command),
    onSuccess: async ({ proposal_id, chat_id }) => {
      await Promise.all([
        navigate('/proposals/' + proposal_id),
        client.invalidateQueries({ queryKey: keys.proposalIndex() }),
        client.invalidateQueries({ queryKey: keys.architectureEntry() }),
        client.invalidateQueries({ queryKey: keys.chat(chat_id) }),
        client.invalidateQueries({ queryKey: keys.proposalMessages(scope.taskId, chat_id) }),
      ]);
    },
  });

  const prepare = useMutation({
    retry: false,
    mutationFn: async (settings: Settings): Promise<Edit | null> => {
      const direction = row.initiator.name + ' → ' + row.receiver.name;
      const chat = await openDesignDiscussion(scope, ('Параметры · ' + direction).slice(0, 100));
      await client.invalidateQueries({ queryKey: keys.chats() });
      const base = await proposalChoices(scope.taskId, chat.id);
      if (
        base.base_version !== source.version ||
        base.base_digest !== source.digest ||
        !base.analysis_digest
      )
        return null;
      return {
        chatId: chat.id,
        command: {
          operation_id: crypto.randomUUID(),
          design_scope: 'architecture_dialogue',
          expected_digest: source.digest,
          expected_version: source.version,
          expected_base_head: base.base_head,
          expected_observed_head: base.observed_head,
          analysis_digest: base.analysis_digest,
          subject_id: row.id,
          projection: 'interactions',
          intent: 'change',
          view_id: viewId,
          connection_edit: settings,
          request_text: 'Изменить параметры вызова ' + direction,
          confirm_evidence: true,
        },
      };
    },
    onSuccess: (edit) => {
      if (edit) mutation.mutate(edit);
    },
  });

  return {
    pending,
    busy: prepare.isPending || mutation.isPending,
    error:
      prepare.data === null
        ? 'Откройте текущий черновик с принятыми требованиями, чтобы изменить параметры.'
        : prepare.error || mutation.error
          ? proposalError(prepare.error ?? mutation.error)
          : null,
    submit: (settings: Settings) => {
      if (pending) mutation.mutate(pending);
      else prepare.mutate(settings);
    },
  };
}
