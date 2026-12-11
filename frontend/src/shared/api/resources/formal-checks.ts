import { z } from 'zod';
import { ApiError } from '../errors/api-error';
import { resourceRequest } from '../transport/resource-client';
import { diagramSourceKey } from './diagrams';
import {
  zCheckJournal,
  zCheckJournalSelection,
  zFormalCheckRun,
  zFormalCheckReceipt,
  zManualCoverageView,
  zStartFormalChecks,
  zConfirmManualCoverage,
  zConfirmRiskVerification,
  zRiskVerificationView,
  zCheckEvidenceSource,
} from '../generated/zod.gen';

export type CheckJournal = z.infer<typeof zCheckJournal>;
export type CheckRow = CheckJournal['results'][number];
export type CheckRequirement = CheckJournal['requirements'][number];
export type CheckSubject = CheckJournal['available_subjects'][number];
export type CheckRisk = CheckJournal['risks'][number];
export type CheckEvidenceSource = CheckJournal['available_evidence_sources'][number];
export type RiskVerification = CheckJournal['risk_verifications'][number];
export type CheckRun = z.infer<typeof zFormalCheckRun>;
export type CheckReceipt = z.infer<typeof zFormalCheckReceipt>;
export type ManualCoverage = z.infer<typeof zManualCoverageView>;
export type CheckSelection = z.infer<typeof zCheckJournalSelection>;
export type CheckFixContext = CheckRow['fix_context'];
export const startFormalChecksSchema = zStartFormalChecks;
export const confirmCoverageSchema = zConfirmManualCoverage;
export const confirmRiskVerificationSchema = zConfirmRiskVerification;
export type StartFormalChecks = z.infer<typeof startFormalChecksSchema>;
export type ConfirmCoverage = z.infer<typeof confirmCoverageSchema>;
export type ConfirmRiskVerification = z.infer<typeof confirmRiskVerificationSchema>;
const root = (taskId: string) => `/tasks/${taskId}/architecture-checks`;

export const readCheckRuns = (taskId: string) =>
  resourceRequest(`${root(taskId)}/runs`, z.array(zFormalCheckRun));
export const readCheckRun = (taskId: string, runId: string) =>
  resourceRequest(`${root(taskId)}/runs/${encodeURIComponent(runId)}`, zFormalCheckRun);
export async function readCheckJournal(
  taskId: string,
  selection: CheckSelection,
): Promise<CheckJournal> {
  const journal = await resourceRequest(`${root(taskId)}/journal`, zCheckJournal, {
    method: 'POST',
    body: JSON.stringify(selection),
  });
  if (journal.task_id !== taskId)
    throw new ApiError(409, 'check_scope_mismatch', 'Журнал относится к другой задаче.');
  if (diagramSourceKey(journal.source) !== diagramSourceKey(selection.source))
    throw new ApiError(409, 'check_snapshot_mismatch', 'Журнал относится к другому снимку.');
  if (selection.run_id && journal.selected_run?.id !== selection.run_id)
    throw new ApiError(409, 'check_snapshot_mismatch', 'Запуск относится к другому снимку.');
  return journal;
}
export const startFormalChecks = (taskId: string, command: StartFormalChecks) =>
  resourceRequest(`${root(taskId)}/runs`, zFormalCheckReceipt, {
    method: 'POST',
    body: JSON.stringify(command),
  });
export const confirmCoverage = (taskId: string, command: ConfirmCoverage) =>
  resourceRequest(`${root(taskId)}/manual-coverage`, zManualCoverageView, {
    method: 'POST',
    body: JSON.stringify(command),
  });
export const confirmRiskVerification = (taskId: string, command: ConfirmRiskVerification) =>
  resourceRequest(`${root(taskId)}/risk-verifications`, zRiskVerificationView, {
    method: 'POST',
    body: JSON.stringify(command),
  });
export const readCheckEvidenceSources = (taskId: string, versionId: string) =>
  resourceRequest(
    `${root(taskId)}/evidence-sources?${new URLSearchParams({ version_id: versionId }).toString()}`,
    z.array(zCheckEvidenceSource),
  );

const errors: Readonly<Record<string, string>> = {
  operation_conflict:
    'Сохранённая команда относится к другому содержимому. Проверьте исходную операцию.',
  check_snapshot_mismatch:
    'Основание изменилось. Выберите текущую редакцию и повторно проверьте данные.',
  check_snapshot_stale:
    'Основание изменилось. Откройте текущую редакцию и повторно проверьте область и источники покрытия.',
  check_scope_mismatch: 'Журнал относится к другой задаче. Результаты не показаны.',
  check_subject_invalid:
    'Объект или связь изменились. Выберите их точную редакцию и подтвердите область заново.',
  check_requirement_invalid:
    'Требование изменилось или отсутствует в этом снимке. Откройте его текущую редакцию.',
  check_scope_invalid: 'Выберите конкретные объекты или связи выбранной редакции.',
  check_risk_invalid:
    'Допущение не соответствует принятому анализу этого снимка. Откройте его актуальное основание.',
  check_not_completed: 'Запуск ещё не завершён. Дождитесь сохранённых результатов этой проверки.',
  check_fix_unavailable:
    'По этому результату нельзя подготовить исправление. Откройте актуальную проверку.',
  check_fix_context_changed:
    'Основание исправления изменилось. Выполните проверки текущей редакции и рассмотрите новое замечание.',
  check_source_unavailable:
    'Не удалось подтвердить источник. Восстановите исходную версию и проверьте основание.',
  not_found: 'Проверка или снимок недоступны в этой задаче. Текущая редакция не подставляется.',
  permission_denied: 'Нет права сохранять проверки или ручное покрытие в этой задаче.',
  access_denied: 'Нет доступа к проверкам этой задачи.',
};

export function formalCheckError(error: unknown): string {
  if (!(error instanceof ApiError))
    return 'Не удалось получить результат. Проверьте подключение и повторите исходную команду.';
  const known = errors[error.code ?? ''];
  if (known) return known;
  return error.status === 422
    ? 'Проверьте выбранную область, источник, основание и явное подтверждение.'
    : 'Не удалось выполнить действие. Обновите журнал выбранной редакции и повторите.';
}
