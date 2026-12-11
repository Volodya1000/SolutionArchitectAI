export const clarificationErrors: Readonly<Record<string, string>> = {
  source_versions_changed:
    'Источники вопроса изменились. Черновик сохранён; проверьте актуальную ревизию.',
  stale_assumption_revision:
    'Допущение уже изменилось. Причина решения сохранена; проверьте актуальную ревизию.',
  stale_question_revision:
    'Ревизия вопроса изменилась. Черновик сохранён; проверьте новое основание перед отправкой.',
  source_versions_mismatch: 'Набор источников изменился. Обновите вопрос перед отправкой.',
  question_already_decided: 'По этой ревизии уже сохранено решение. Черновик сохранён.',
  blocking_questions_open: 'Остались открытые блокирующие вопросы.',
};
