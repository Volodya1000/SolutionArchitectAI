import type { z } from 'zod';
import { commandOutcomeUnknown } from '../../shared/api/errors/command-errors';
import { useCommandMutation } from '../../shared/hooks/use-command-mutation';

export function useCheckCommand<Command extends { operation_id: string }, Result>(options: {
  key: string;
  schema: z.ZodType<Command>;
  execute: (command: Command) => Promise<Result>;
  onSuccess: (result: Result) => Promise<unknown> | void;
}) {
  const state = useCommandMutation({ ...options, outcomeUnknown: commandOutcomeUnknown });
  return { ...state, blocked: state.mutation.isPending || state.pending !== null };
}
