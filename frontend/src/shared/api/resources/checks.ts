import { z } from 'zod';
import {
  zCheckJournal,
  zCheckCommandInput,
  zCheckRecord,
  zFailedRequest,
  zHttpObservation,
  zRequestMeasurementInput,
  zTimeoutPlan,
} from '../generated/zod.gen';
import { resourceRequest } from '../transport/resource-client';

export type Journal = z.infer<typeof zCheckJournal>;
export type Report = z.infer<typeof zCheckRecord>;
export type TimeoutPlan = z.infer<typeof zTimeoutPlan>;
export type Measurement = z.infer<typeof zRequestMeasurementInput>;
export const checkSchema = zCheckCommandInput;
export type CheckCommand = z.infer<typeof checkSchema>;

// Imported files may contain secrets or a pre-computed verdict. Never strip unknown fields silently.
export const measurementFile = zRequestMeasurementInput
  .strict()
  .extend({
    plan: zTimeoutPlan.strict(),
    result: z.union([zHttpObservation.strict(), zFailedRequest.strict()]),
  })
  .refine(
    (m) =>
      m.timeout_ms === m.plan.limit_ms &&
      (m.environment === 'loopback') === (m.simulated_delay_ms != null) &&
      (m.result.kind !== 'response' || m.elapsed_us >= (m.simulated_delay_ms ?? 0) * 1000),
  );
const path = (task: string) => '/tasks/' + task + '/architecture-checks/runs';
export const readChecks = (task: string) => resourceRequest(path(task), zCheckJournal);
export const runCheck = (command: CheckCommand) =>
  resourceRequest(path(command.task_id), zCheckRecord, {
    method: 'POST',
    body: JSON.stringify(command),
  });
