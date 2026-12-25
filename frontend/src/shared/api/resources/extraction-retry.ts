import type { z } from 'zod';
import {
  zExtractionRetry,
  zExtractionRetryAvailability,
  zExtractionRetryReceipt,
  zExtractionRetryReason,
  zSourceCorrection,
} from '../generated/zod.gen';
import { ApiError } from '../errors/api-error';
import { useTaskApiFactory, type TaskScope } from '../scope/task-context';

export const extractionRetrySchema = zExtractionRetry;
export type ExtractionRetryCommand = z.infer<typeof zExtractionRetry>;
export type ExtractionRetryAvailability = z.infer<typeof zExtractionRetryAvailability>;
export type SourceCorrection = z.infer<typeof zSourceCorrection>;

function createApi(scope: TaskScope) {
  const path = (runId: string) => `/extractions/${encodeURIComponent(runId)}/retry`;
  const readRetryAvailability = (runId: string) =>
    scope.resource(path(runId), zExtractionRetryAvailability);
  const retryExtraction = async (runId: string, command: ExtractionRetryCommand) => {
    const receipt = await scope.resource(path(runId), zExtractionRetryReceipt, {
      method: 'POST',
      body: JSON.stringify(command),
    });
    if (
      receipt.run_id !== runId ||
      receipt.operation_id !== command.operation_id ||
      receipt.expected_requests !== command.expected_requests
    )
      throw new Error(
        'Ответ относится к другому анализу или команде. Исход повтора не подтверждён.',
      );
    return receipt;
  };
  return { readRetryAvailability, retryExtraction };
}

export const useExtractionRetryApi = () => useTaskApiFactory(createApi);

export function extractionRetryReason(code: string | null) {
  return zExtractionRetryReason.safeParse(code).data;
}

export function retryDefinitelyRejected(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false;
  if (error.status === 400) return error.code === 'unsupported';
  if (error.status !== 409) return false;
  if (error.code === 'expected_requests_changed') return true;
  const reason = extractionRetryReason(error.code);
  return reason !== undefined && reason !== 'permission_denied';
}
