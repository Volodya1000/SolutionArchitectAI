import { commandOutcomeUnknown } from '../errors/command-errors';
import { z } from 'zod';
import { ApiError } from '../errors/api-error';
import { resourceRequest } from '../transport/resource-client';
import {
  zOperationView,
  zPublicationResult,
  zPublishDraft,
  zTaskArchitectureStatus,
  zPublishApiTasksTaskIdArchitecturePublicationsPostResponse,
  zDraftView,
} from '../generated/zod.gen';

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

const selectedDraftSchema = zDraftView.pick({ task_id: true, version: true, canonical_json: true });

export async function verifySelectedDraft(
  taskId: string,
  version: number,
  expectedDigest: string,
): Promise<void> {
  const draft = await resourceRequest(
    `/tasks/${taskId}/architecture-draft/revisions/${String(version)}`,
    selectedDraftSchema,
  );
  if (draft.task_id !== taskId || draft.version !== version || draft.canonical_json === null)
    throw new PublicationPreflightError(
      'Принятый черновик недоступен в указанной задаче и редакции.',
    );
  const hash = await crypto.subtle.digest(
    'SHA-256',
    new TextEncoder().encode(draft.canonical_json),
  );
  const digest = Array.from(new Uint8Array(hash), (byte) =>
    byte.toString(16).padStart(2, '0'),
  ).join('');
  if (digest !== expectedDigest)
    throw new PublicationPreflightError(
      'Digest принятого черновика не совпадает с сохранённым предложением. Публикация остановлена.',
    );
}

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
  const block = publicationBlock(
    status,
    command.selection?.expected_current_version ?? command.draft_version,
  );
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
    throw new PublicationReceiptError(
      'Не удалось сверить квитанцию публикации. Повторите проверку сохранённой операции.',
      { cause: error },
    );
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
  command: PublicationCommand,
  response: PublicationResponse,
): void {
  verifyReceiptIdentity(taskId, command, response);
  const receipt = publicationReceipt(response);
  if (receipt) verifyReceiptIdentity(taskId, command, receipt);
  if ('outcome' in response && response.outcome === 'succeeded' && !receipt)
    throw new PublicationReceiptError(
      'В операции отсутствует квитанция публикации. Проверьте сохранённую публикацию.',
    );
}

function verifyReceiptIdentity(
  taskId: string,
  command: PublicationCommand,
  receipt: Pick<PublicationResponse, 'operation_id' | 'task_id' | 'draft_version'>,
): void {
  if (receipt.operation_id !== command.operation_id || receipt.task_id !== taskId)
    throw new PublicationReceiptError(
      'Квитанция относится к другой операции. Проверьте сохранённую публикацию.',
    );
  if (receipt.draft_version !== command.draft_version)
    throw new PublicationReceiptError(
      'Редакция квитанции не совпадает с принятым предложением. Проверьте сохранённую публикацию.',
    );
}

export function publicationUnknown(error: unknown): boolean {
  if (error instanceof PublicationPreflightError) return false;
  return commandOutcomeUnknown(error);
}

const errors: Readonly<Record<string, string>> = {
  reconciliation_required: 'Требуется сверка публикации с Git. Обновите состояние ветки задачи.',
  applicability_review_stale:
    'Подтверждение применимости устарело: принятое решение или его контекст изменились. Перед публикацией нужен явный пересмотр архитектора.',
  applicability_review_untrusted:
    'Проверка применимости в JSON не заменяет серверное принятие. Примите проверенное предложение через его карточку перед публикацией.',
  draft_version_conflict: 'Версия черновика изменилась. Публикация другой редакции не выполняется.',
  git_head_conflict: 'Git HEAD изменился. Проверьте базу перед публикацией.',
  draft_base_conflict: 'База черновика требует проверки перед публикацией.',
  draft_digest_mismatch:
    'Выбранная редакция не совпала с рассмотренным снимком. Обновите историю и diff.',
  publication_review_conflict:
    'Изменения или состояние задачи изменились после рассмотрения. Обновите diff и подтвердите его заново.',
  architecture_model_invalid:
    'Выбранная редакция не прошла проверку структуры. Исправьте черновик перед публикацией.',
  source_pin_unverifiable:
    'Не удалось подтвердить закреплённые источники редакции. Проверьте доступность исходных версий.',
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
