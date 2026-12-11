import type { z } from 'zod';
import { resourceRequest } from '../transport/resource-client';
import { PublicationPreflightError, PublicationReceiptError } from './publications';
import {
  zDraftPublicationReview,
  zDraftBaseReview,
  zAcceptDraftBase,
  zDraftView,
} from '../generated/zod.gen';
import type { RepositoryHistory } from './repository';

export type PublicationReview = z.infer<typeof zDraftPublicationReview>;
export type BaseReview = z.infer<typeof zDraftBaseReview>;
export type BaseCommand = z.infer<typeof zAcceptDraftBase>;
export const baseCommandSchema = zAcceptDraftBase;
export async function publicationReview(
  taskId: string,
  version: number,
  history: RepositoryHistory,
) {
  const head = history.status.observed_head;
  const result = await resourceRequest(
    `/tasks/${taskId}/architecture/publication-review?draft_version=${String(version)}&head=${head ?? ''}`,
    zDraftPublicationReview,
  );
  const selected = history.drafts.find((draft) => draft.version === version);
  if (
    result.task_id !== taskId ||
    result.draft_version !== version ||
    result.draft_digest !== selected?.model_digest ||
    result.expected_head !== head ||
    result.current_draft_version !== history.status.draft_version
  )
    throw new PublicationPreflightError(
      'Состояние задачи изменилось. Обновите историю перед рассмотрением diff.',
    );
  verifyReviewContext(result, history);
  return result;
}
function verifyReviewContext(result: PublicationReview, history: RepositoryHistory) {
  const selected = history.drafts.find((draft) => draft.version === result.draft_version);
  const current = history.drafts.find((draft) => draft.version === history.status.draft_version);
  if (
    result.draft_base !== selected?.base_head ||
    result.current_draft_digest !== current?.model_digest ||
    result.current_draft_base !== history.status.draft_base ||
    result.diff.from_sha !== result.expected_head
  )
    throw new PublicationPreflightError(
      'Основание diff не совпало с выбранными редакциями. Обновите историю.',
    );
}
export async function reviewDraftBase(taskId: string, head: string, version: number) {
  const result = await resourceRequest(
    `/tasks/${taskId}/architecture-draft/base-review?head=${head}`,
    zDraftBaseReview,
  );
  if (result.task_id !== taskId || result.new_head !== head || result.draft_version !== version)
    throw new PublicationPreflightError(
      'База или текущий черновик изменились. Обновите историю и рассмотрите diff заново.',
    );
  return result;
}
export async function acceptDraftBase(taskId: string, command: BaseCommand) {
  const result = await resourceRequest(
    `/tasks/${taskId}/architecture-draft/accept-base`,
    zDraftView,
    {
      method: 'POST',
      body: JSON.stringify(command),
    },
  );
  if (
    result.task_id !== taskId ||
    result.base_head !== command.new_head ||
    result.version !== command.expected_version + 1
  )
    throw new PublicationReceiptError(
      'Ответ принятия базы не соответствует исходной команде. Проверьте историю задачи.',
    );
  return result;
}
