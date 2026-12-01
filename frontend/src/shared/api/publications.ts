import { z } from 'zod';
import { ApiError } from './api-error';
import { resourceRequest } from './resource-client';
import {
  zOperationView,
  zPublicationResult,
  zPublishDraft,
  zTaskArchitectureStatus,
  zPublishApiTasksTaskIdArchitecturePublicationsPostResponse,
} from './generated/zod.gen';

export const publicationCommandSchema = zPublishDraft;
export const publicationResponseSchema = zPublishApiTasksTaskIdArchitecturePublicationsPostResponse;
export type PublicationCommand = z.infer<typeof publicationCommandSchema>;
export type PublicationResponse = z.infer<typeof publicationResponseSchema>;
export type ArchitectureStatus = z.infer<typeof zTaskArchitectureStatus>;
export const architectureStatus = (taskId: string) =>
  resourceRequest(`/tasks/${taskId}/architecture`, zTaskArchitectureStatus);
export const publishDraft = (taskId: string, command: PublicationCommand) =>
  resourceRequest(`/tasks/${taskId}/architecture/publications`, publicationResponseSchema, {
    method: 'POST',
    body: JSON.stringify(command),
  });
export const publicationOperation = (taskId: string, operationId: string) =>
  resourceRequest(`/tasks/${taskId}/architecture/operations/${operationId}`, zOperationView);

export class PublicationPreflightError extends Error {}
export class PublicationReceiptError extends Error {}

export function publicationBlock(
  status: ArchitectureStatus,
  acceptedVersion: number,
): string | null {
  if (status.draft_version !== acceptedVersion)
    return `Принятый черновик №${String(acceptedVersion)} больше не является текущим. Публикация другой версии недоступна.`;
  if (status.binding.git_state !== 'ready')
    return 'Состояние Git требует подготовки или сверки базы задачи.';
  if (!status.observed_head || status.observed_head !== status.binding.head_sha)
    return 'Git HEAD не совпадает с записанной редакцией задачи. Сначала выполните сверку базы.';
  if (status.pending_operations.length > 0)
    return 'В задаче уже выполняется архитектурная операция. Сначала проверьте её результат.';
  return null;
}

export async function verifyPublicationHead(
  taskId: string,
  command: PublicationCommand,
): Promise<void> {
  const status = await architectureStatus(taskId);
  const block = publicationBlock(status, command.draft_version);
  if (block) throw new PublicationPreflightError(block);
  if (status.observed_head !== command.expected_head)
    throw new PublicationPreflightError(
      'Git HEAD изменился после просмотра. Обновите состояние перед публикацией.',
    );
}

export async function recoverPublication(
  taskId: string,
  command: PublicationCommand,
): Promise<PublicationResponse> {
  let operation;
  try {
    operation = await publicationOperation(taskId, command.operation_id);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return publishDraft(taskId, command);
    throw error;
  }
  if (operation.outcome === 'pending' && operation.recovery_status === 'retryable')
    return publishDraft(taskId, command);
  return operation;
}

export function publicationReceipt(response: PublicationResponse | null) {
  if (!response) return null;
  const direct = zPublicationResult.safeParse(response);
  if (direct.success) return direct.data;
  if (!('outcome' in response) || response.outcome !== 'succeeded') return null;
  return zPublicationResult.safeParse(response.result).data ?? null;
}

export function terminalPublication(response: PublicationResponse): boolean {
  return !('outcome' in response) || response.outcome !== 'pending';
}

export function verifyPublicationResponse(
  taskId: string,
  digest: string,
  command: PublicationCommand,
  response: PublicationResponse,
): void {
  if (response.operation_id !== command.operation_id || response.task_id !== taskId)
    throw new PublicationReceiptError(
      'Квитанция относится к другой операции. Проверьте сохранённую публикацию.',
    );
  const receipt = publicationReceipt(response);
  if (
    receipt &&
    (receipt.draft_version !== command.draft_version || receipt.model_digest !== digest)
  )
    throw new PublicationReceiptError(
      'Редакция или digest квитанции не совпадают с принятым предложением. Проверьте сохранённую публикацию.',
    );
  if ('outcome' in response && response.outcome === 'succeeded' && !receipt)
    throw new PublicationReceiptError(
      'В операции отсутствует квитанция публикации. Проверьте сохранённую публикацию.',
    );
}

export function publicationUnknown(error: unknown): boolean {
  if (error instanceof PublicationPreflightError) return false;
  return !(error instanceof ApiError) || error.status >= 500;
}

const errors: Readonly<Record<string, string>> = {
  draft_version_conflict: 'Версия черновика изменилась. Публикация другой редакции не выполняется.',
  git_head_conflict: 'Git HEAD изменился. Проверьте базу перед публикацией.',
  draft_base_conflict: 'База черновика требует проверки перед публикацией.',
  permission_denied: 'Нет права публиковать архитектуру в этой задаче.',
  access_denied: 'Нет права публиковать архитектуру в этой задаче.',
  operation_conflict: 'Идентификатор публикации уже использован для другого содержимого.',
  not_found: 'Операция публикации пока не найдена. Проверьте или повторите сохранённую команду.',
};
export function publicationError(error: unknown): string {
  if (error instanceof PublicationPreflightError || error instanceof PublicationReceiptError)
    return error.message;
  if (error instanceof ApiError) return publicationFailure(error.code ?? '');
  return 'Результат публикации не подтверждён. Проверьте подключение и исходную операцию.';
}
export function publicationFailure(code: string): string {
  return (
    errors[code] ??
    'Публикация не завершена. Проверьте сохранённую операцию и состояние базы задачи.'
  );
}
