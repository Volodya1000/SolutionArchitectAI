import { z } from 'zod';
import {
  zRefinementActionApiChatsChatIdRequirementRefinementPostBody as zRefinementAction,
  zRefinementEvent,
  zRefinementReview,
  zRequirementRefinement,
} from '../generated/zod.gen';
import { useTaskApiFactory, type TaskScope } from '../scope/task-context';

export type RefinementCommand = z.infer<typeof zRefinementAction>;
export type RefinementReview = z.infer<typeof zRefinementReview>;
export type RefinementEvent = z.infer<typeof zRefinementEvent>;
export type Refinement = z.infer<typeof zRequirementRefinement>;
export const refinementCommandSchema = zRefinementAction;

function createApi(scope: TaskScope) {
  const path = (chatId: string) => `/chats/${encodeURIComponent(chatId)}/requirement-refinement`;
  return {
    read: (chatId: string) => scope.resource(path(chatId), zRefinementReview),
    execute: (chatId: string, command: RefinementCommand) =>
      scope.resource(path(chatId), zRefinementEvent, {
        method: 'POST',
        body: JSON.stringify(command),
        headers: { 'Content-Type': 'application/json' },
      }),
    list: (runId: string) =>
      scope.resource(
        `/extractions/${runId}/requirement-refinements`,
        z.array(zRequirementRefinement),
      ),
    latest: (runId: string, requirementId: string) =>
      scope.resource(
        `/extractions/${runId}/requirements/${requirementId}/refinement`,
        zRequirementRefinement.nullable(),
      ),
  };
}
export const useRefinementApi = () => useTaskApiFactory(createApi);
