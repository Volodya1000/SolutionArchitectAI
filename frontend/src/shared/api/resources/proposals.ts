import { z } from 'zod';
import { resourceRequest as request } from '../transport/resource-client';
import { ApiError } from '../errors/api-error';

import {
  zProposalChoices as choicesSchema,
  zProposalView as proposalSchema,
  zProposalProgress as progressSchema,
  zProposalReceipt as receiptSchema,
  zStartFirstDesign,
  zStartDialogue,
  zStartProposal,
  zProposalCommand,
  zApplicabilityView,
  zConfirmApplicability,
} from '../generated/zod.gen';

export const confirmApplicabilitySchema = zConfirmApplicability;
export type ApplicabilityView = z.infer<typeof zApplicabilityView>;
export type ConfirmApplicability = z.infer<typeof confirmApplicabilitySchema>;
export const readApplicability = (taskId: string, proposalId: string, signal: AbortSignal) =>
  request(`${proposalRoot(taskId)}/proposals/${proposalId}/applicability`, zApplicabilityView, {
    signal,
  });
export const confirmApplicability = (
  taskId: string,
  proposalId: string,
  command: ConfirmApplicability,
) =>
  request(`${proposalRoot(taskId)}/proposals/${proposalId}/applicability`, proposalSchema, {
    method: 'POST',
    body: JSON.stringify(command),
  });

export const dialogueSchema = zStartDialogue;
export type StartDialogue = z.infer<typeof dialogueSchema>;
export const firstDesignSchema = zStartFirstDesign;
export type StartFirstDesign = z.infer<typeof firstDesignSchema>;
export const startProposalSchema = zStartProposal
  .extend({
    design_scope: zStartProposal.shape.design_scope.removeDefault(),
  })
  .required({
    parent_proposal_id: true,
    feedback: true,
  });
export const proposalDecisionSchema = zProposalCommand.required();
export const pendingProposalDecisionSchema = z.object({
  action: z.enum(['reject', 'cancel', 'accept']),
  command: proposalDecisionSchema,
});
export type ProposalChoices = z.infer<typeof choicesSchema>;
export type ProposalView = z.infer<typeof proposalSchema>;
export type ProposalProgress = z.infer<typeof progressSchema>;
export type ProposalReceipt = z.infer<typeof receiptSchema>;
export type StartProposal = z.infer<typeof startProposalSchema>;
export type PendingProposalDecision = z.infer<typeof pendingProposalDecisionSchema>;
export const proposalRoot = (taskId: string) => `/tasks/${taskId}`;
export const proposalChoices = (taskId: string, chatId: string) =>
  request(`${proposalRoot(taskId)}/chats/${chatId}/proposal-choices`, choicesSchema);
export const startProposal = (
  taskId: string,
  chatId: string,
  command: StartProposal | StartFirstDesign | StartDialogue,
) =>
  request(`${proposalRoot(taskId)}/chats/${chatId}/proposals`, receiptSchema, {
    method: 'POST',
    body: JSON.stringify(command),
  });
export const proposalMessages = (taskId: string, chatId: string) =>
  request(`${proposalRoot(taskId)}/chats/${chatId}/proposals`, z.array(z.uuid()));
export const readProposal = (taskId: string, proposalId: string, signal: AbortSignal) =>
  request(`${proposalRoot(taskId)}/proposals/${proposalId}`, proposalSchema, { signal });
export const readProposalProgress = (taskId: string, proposalId: string, signal: AbortSignal) =>
  request(`${proposalRoot(taskId)}/proposals/${proposalId}/status`, progressSchema, { signal });
export const decideProposal = (
  taskId: string,
  proposalId: string,
  decision: PendingProposalDecision,
) => {
  const path = `${proposalRoot(taskId)}/proposals/${proposalId}/${decision.action}`;
  const options = { method: 'POST', body: JSON.stringify(decision.command) };
  return decision.action === 'accept'
    ? request(path, proposalSchema, options)
    : request(path, receiptSchema, options);
};
export const proposalSource = (taskId: string, version: number, sourceId: string) =>
  `/api/tasks/${taskId}/architecture-draft/revisions/${String(version)}/sources/${sourceId}/parsed`;

export const discussionDiagnostics: Readonly<Record<string, string>> = {
  proposal_refinement_changed: 'Изменилась согласованная редакция требования.',
  proposal_related_refinement_changed: 'Изменилась связанная согласованная редакция.',
  proposal_analysis_changed: 'Изменился анализ требований.',
  proposal_requirement_changed: 'Изменилось требование в анализе.',
  proposal_source_changed: 'Изменилась версия исходного документа или его содержимое.',
  proposal_decision_changed: 'Изменилась редакция решения архитектора.',
  proposal_verification_changed: 'Изменился результат проверки допущения.',
  proposal_risk_changed: 'Изменился риск допущения или меры его снижения.',
  proposal_addendum_changed: 'Выбранное дополнение к BRD изменилось или недоступно.',
};
const errors: Readonly<Record<string, string>> = {
  ...discussionDiagnostics,
  sketch_proposal_base_mismatch:
    'Выбранный эскиз относится к другой базе. Подготовьте эскиз по текущему черновику и проверьте основание предложения.',
  sketch_unavailable:
    'Не удалось открыть выбранный эскиз. Обновите его карточку перед предложением.',
  discussion_closed:
    'Обсуждение завершено. Откройте исходную тему и возобновите её перед новым предложением.',
  proposal_base_changed:
    'База предложения изменилась. Обновите основания и повторно проверьте редакцию.',
  draft_version_conflict:
    'База предложения изменилась. Обновите основания и повторно проверьте редакцию.',
  proposal_base_unavailable:
    'База задачи требует подготовки или проверки. Проверьте состояние Git и базы черновика.',
  proposal_base_pending:
    'Операция с архитектурой ещё не завершена. Проверьте её результат и обновите основания.',
  git_head_conflict: 'Git HEAD задачи изменился. Сверьте базу черновика перед новым предложением.',
  draft_base_conflict: 'Проверьте и подтвердите базу черновика перед новым предложением.',
  proposal_draft_missing: 'Сначала сохраните текущий архитектурный черновик.',
  proposal_draft_invalid:
    'Текущий черновик не прошёл структурную проверку. Исправьте его перед новым предложением.',
  proposal_analysis_invalid:
    'Сначала примите завершённый цикл анализа требований в текущий черновик.',
  proposal_requirement_conflict:
    'Редакция требования или его основание изменились. Обновите основания и проверьте выбранное требование.',
  proposal_revision_conflict:
    'Ссылки на редакции модели не прошли проверку. Проверьте текущий черновик.',
  proposal_rule_conflict:
    'Сначала разрешите обязательный конфликт, связанный с выбранным требованием, и примите результат анализа.',
  proposal_question_open:
    'Остался открытый вопрос по выбранному требованию. Ответьте на него и примите результат анализа.',
  proposal_decision_conflict:
    'Принятое решение о назначении ответственности требует отдельного пересмотра.',
  proposal_view_unavailable:
    'Выбранный логический вид недоступен. Обновите основания и выберите существующий именованный вид.',
  source_pin_unverifiable:
    'Обязательный источник недоступен или не прошёл проверку. Восстановите исходную версию и обновите основания.',
  proposal_scope_mismatch: 'Предложение или основание недоступно в этой задаче.',
  proposal_snapshot_corrupt:
    'Сохранённая база предложения недоступна. Исторический результат не заменяется текущей моделью.',
  proposal_invalid_selection:
    'Проверьте состав. Снимите выбор с зависимых связей, убедитесь, что названия уникальны и сохранены данные, участники, потоки, вызовы и основания решений.',
  proposal_review_conflict: 'Результат review изменился. Обновите предложение перед решением.',
  proposal_state_conflict:
    'Предложение уже рассмотрено или действие недоступно. Обновите карточку.',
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
  if (error.code === 'proposal_invalid_selection' && error.message.includes('требует'))
    return error.message;
  if (error.code === 'analysis_version_conflict')
    return 'Основа устарела. Повторите анализ последней версии документа и примите его заново.';
  if (error.status === 422)
    return 'Проверьте запрос и основание. Запрос, отзыв и причина должны содержать от 1 до 4 000 символов.';
  return (
    errors[error.code ?? ''] ??
    'Не удалось выполнить действие. Обновите основания или предложение и повторите.'
  );
}
