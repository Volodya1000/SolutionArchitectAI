import type { z } from 'zod';
import { zCheckJournal, zCheckCommandInput, zCheckRecord } from '../generated/zod.gen';
import { resourceRequest } from '../transport/resource-client';

export type Journal = z.infer<typeof zCheckJournal>;
export type Report = z.infer<typeof zCheckRecord>;
export const checkSchema = zCheckCommandInput;
export type CheckCommand = z.infer<typeof checkSchema>;
const path = (task: string) => '/tasks/' + task + '/architecture-checks/runs';
export const readChecks = (task: string) => resourceRequest(path(task), zCheckJournal);
export const runCheck = (command: CheckCommand) =>
  resourceRequest(path(command.task_id), zCheckRecord, {
    method: 'POST',
    body: JSON.stringify(command),
  });
