import { z } from 'zod';
import { resourceRequest as request } from './resource-client';
import { ApiError } from './api-error';

const requirementSchema = z.object({
  id: z.string(),
  revision: z.number().int(),
  code: z.string().nullable(),
  title: z.string(),
  text: z.string(),
  sources: z.array(z.object({ id: z.string(), quote: z.string(), locator: z.string() })),
});
const choicesSchema = z.object({
  base_version: z.number().int(),
  base_digest: z.string(),
  base_head: z.string(),
  observed_head: z.string(),
  requirements: z.array(requirementSchema),
  views: z.array(z.object({ id: z.string(), name: z.string() })),
});
const proposalSchema = z.object({
  proposal_id: z.string(),
  message_id: z.string(),
  task_id: z.string(),
  chat_id: z.string(),
  parent_proposal_id: z.string().nullable(),
  request_text: z.string(),
  status: z.string(),
  base_version: z.number().int(),
  base_digest: z.string(),
  base_head: z.string(),
  observed_head: z.string(),
  input_digest: z.string().nullable(),
  candidate_digest: z.string().nullable(),
  review_digest: z.string().nullable(),
  requirement: requirementSchema,
  view_id: z.string(),
  rationale: z.string().nullable(),
  alternative: z.string().nullable(),
  question: z.string().nullable(),
  diff: z.array(
    z.object({ path: z.string(), before: z.string().nullable(), after: z.string().nullable() }),
  ),
  diagnostics: z.array(z.string()),
  affected_ids: z.array(z.string()),
  affected_views: z.array(z.string()),
  author_name: z.string(),
  created_at: z.string(),
  reason: z.string().nullable(),
  feedback: z.string().nullable(),
  accepted_version: z.number().int().nullable(),
  accepted_digest: z.string().nullable(),
  actions: z.array(z.string()),
});
export const startProposalSchema = z.object({
  operation_id: z.uuid(),
  request_text: z.string(),
  expected_version: z.number().int(),
  expected_digest: z.string(),
  requirement_id: z.string(),
  requirement_revision: z.number().int(),
  view_id: z.string(),
  confirm_evidence: z.literal(true),
  parent_proposal_id: z.string().nullable(),
  feedback: z.string().nullable(),
});
export const proposalDecisionSchema = z.object({
  operation_id: z.uuid(),
  expected_review_digest: z.string().nullable(),
  expected_version: z.number().int(),
  reason: z.string().nullable(),
});
export const pendingProposalDecisionSchema = z.object({
  action: z.enum(['reject', 'cancel', 'accept']),
  command: proposalDecisionSchema,
});
export type ProposalChoices = z.infer<typeof choicesSchema>;
export type ProposalView = z.infer<typeof proposalSchema>;
export type StartProposal = z.infer<typeof startProposalSchema>;
export type PendingProposalDecision = z.infer<typeof pendingProposalDecisionSchema>;
export const proposalRoot = (taskId: string) => `/tasks/${taskId}`;
export const proposalChoices = (taskId: string, chatId: string) =>
  request(`${proposalRoot(taskId)}/chats/${chatId}/proposal-choices`, choicesSchema);
export const startProposal = (taskId: string, chatId: string, command: StartProposal) =>
  request(`${proposalRoot(taskId)}/chats/${chatId}/proposals`, proposalSchema, {
    method: 'POST',
    body: JSON.stringify(command),
  });
export const proposalMessages = (taskId: string, chatId: string) =>
  request(`${proposalRoot(taskId)}/chats/${chatId}/proposals`, z.array(z.uuid()));
export const readProposal = (taskId: string, proposalId: string) =>
  request(`${proposalRoot(taskId)}/proposals/${proposalId}`, proposalSchema);
export const decideProposal = (
  taskId: string,
  proposalId: string,
  decision: PendingProposalDecision,
) =>
  request(`${proposalRoot(taskId)}/proposals/${proposalId}/${decision.action}`, proposalSchema, {
    method: 'POST',
    body: JSON.stringify(decision.command),
  });
export const proposalSource = (taskId: string, version: number, sourceId: string) =>
  `/api/tasks/${taskId}/architecture-draft/revisions/${String(version)}/sources/${sourceId}/parsed`;

const errors: Readonly<Record<string, string>> = {
  proposal_stale: 'База предложения изменилась. Обновите основания и повторно проверьте редакцию.',
  stale_revision: 'База предложения изменилась. Обновите основания и повторно проверьте редакцию.',
  proposal_review_changed: 'Результат review изменился. Обновите предложение перед решением.',
  permission_denied: 'Нет права изменять архитектуру в этой задаче.',
  access_denied: 'Нет права изменять архитектуру в этой задаче.',
  not_found: 'Предложение или его основание недоступно в этой задаче.',
  operation_conflict:
    'Эта команда уже использована для другого содержимого. Проверьте исходное предложение.',
};
export function proposalError(error: unknown): string {
  if (!(error instanceof ApiError))
    return 'Не удалось получить результат. Проверьте подключение и повторите прежнюю команду.';
  if (error.status === 422)
    return 'Проверьте запрос и основание. Запрос, отзыв и причина должны содержать от 1 до 4 000 символов.';
  return (
    errors[error.code ?? ''] ??
    'Не удалось выполнить действие. Обновите основания или предложение и повторите.'
  );
}
export function proposalOutcomeUnknown(error: unknown): boolean {
  return !(error instanceof ApiError) || error.status >= 500;
}
