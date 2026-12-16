import { z } from 'zod';
import {
  zMitigationEvent,
  zMitigationReview,
  zMitigationBasis,
  zReviewMitigationApiRisksRiskIdMitigationReviewPostBody,
} from '../generated/zod.gen';
import { useTaskApiFactory, type TaskScope } from '../scope/task-context';

export const mitigationCommandSchema = zReviewMitigationApiRisksRiskIdMitigationReviewPostBody;
export type MitigationCommand = z.infer<typeof mitigationCommandSchema>;
export type MitigationReview = z.infer<typeof zMitigationReview>;
export type MitigationEvent = z.infer<typeof zMitigationEvent>;
export const mitigationBasisSchema = zMitigationBasis;

function createApi(scope: TaskScope) {
  const path = (risk: string) => `/risks/${encodeURIComponent(risk)}/mitigation-review`;
  return {
    read: (risk: string) => scope.resource(path(risk), zMitigationReview),
    execute: (risk: string, command: MitigationCommand) =>
      scope.resource(path(risk), zMitigationEvent, {
        method: 'POST',
        body: JSON.stringify(command),
      }),
  };
}
export const useMitigationApi = () => useTaskApiFactory(createApi);
