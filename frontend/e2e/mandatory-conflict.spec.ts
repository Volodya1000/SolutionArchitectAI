import { expect, test } from '@playwright/test';
import {
  fillAnswer,
  openAllQuestions,
  readClarifications,
  runStatus,
  uploadTextAndAnalyze,
} from './clarification-helpers';

test('mandatory conflict survives assumption confirmation and accepts factual resolution in the same run', async ({
  page,
}) => {
  test.setTimeout(90000);
  const { run } = await uploadTextAndAnalyze(
    page,
    Buffer.from(
      [
        '# Обязательное правило [clarification:mandatory-conflict]',
        'Обязательное правило: хранить записи не менее 30 дней.',
        'Требование: удалять записи через 7 дней.',
      ].join('\n\n'),
    ),
  );
  const initial = await readClarifications(page, run);
  expect(initial.questions).toHaveLength(1);
  expect(initial.conflict_assessments[0]?.status).toBe('confirmed');
  expect(initial.conflict_assessments[0]?.sources).toHaveLength(2);
  const question = initial.questions[0];
  if (!question?.mandatory_conflict)
    throw new Error('Expected an independently proven mandatory conflict');
  expect(question.sources).toHaveLength(2);
  expect((await runStatus(page, run)).status).toBe('waiting_input');
  const requests = (await runStatus(page, run)).requests;
  const card = await fillAnswer(page, question, 'Временно принять удаление через 7 дней');
  await expect(card.getByRole('alert')).toContainText(question.mandatory_conflict);
  await expect(card.getByLabel('Принять как допущение', { exact: true })).toHaveCount(0);
  // Historical API clients can leave an assumption behind. It must still block work.
  const historical = await page.request.post(
    `/api/extractions/${run}/questions/${question.id}/answers`,
    {
      data: {
        operation_id: crypto.randomUUID(),
        expected_question_revision: question.revision,
        source_versions: [
          ...new Map(
            question.sources.map((source) => [
              source.version_id,
              { version_id: source.version_id, sha256: source.sha256 },
            ]),
          ).values(),
        ],
        kind: 'assumption',
        text: 'Временно принять удаление через 7 дней',
        basis: 'Решение архитектора по результатам обсуждения',
        assumption: {
          responsible: 'Архитектор',
          verification_condition: 'Проверить обязательный срок',
          consequences: 'Нарушение обязательного срока хранения',
          mitigation: 'Получить фактическое урегулирование',
        },
      },
    },
  );
  expect(historical.ok()).toBe(true);
  await page.reload();
  await openAllQuestions(page);
  await expect
    .poll(async () => (await readClarifications(page, run)).questions[0]?.status)
    .toBe('assumed');
  await expect(card).toContainText('Допущение не устраняет обязательный конфликт');
  expect((await runStatus(page, run)).status).toBe('waiting_input');
  await card.getByRole('link', { name: 'Риск A-07', exact: true }).click();
  const risks = page.getByRole('region', { name: 'Риски A-07', exact: true });
  await expect(risks).toContainText('Нарушение обязательного срока хранения');
  await expect(risks).toContainText('Открыт');
  await risks.getByRole('link', { name: 'Допущение A-01', exact: true }).click();
  const assumed = page.getByRole('region', { name: question.text, exact: true }).first();
  await assumed
    .getByRole('combobox', { name: 'Решение по допущению', exact: true })
    .selectOption('confirm');
  const reason =
    'Проверка допущения завершена; обязательное противоречие ещё требует фактического решения';
  await assumed.getByRole('textbox', { name: 'Причина решения', exact: true }).fill(reason);
  await assumed.getByRole('button', { name: 'Сохранить решение', exact: true }).click();
  await expect
    .poll(async () => (await readClarifications(page, run)).questions[0]?.revision)
    .toBe(2);
  await expect
    .poll(async () => (await readClarifications(page, run)).risks[0]?.status)
    .toBe('closed');
  expect((await runStatus(page, run)).status).toBe('waiting_input');
  await expect(assumed.getByRole('alert')).toContainText(question.mandatory_conflict);
  await expect(assumed).toContainText(reason);
  await expect(
    assumed.getByRole('textbox', { name: 'Ответ архитектора', exact: true }),
  ).toBeVisible();
  await assumed.getByRole('link', { name: 'Риск A-07', exact: true }).click();
  await expect(risks).toContainText('Закрыт');
  await expect(risks).toContainText(reason);
  await risks.getByRole('link', { name: 'Допущение A-01', exact: true }).click();
  const revised = (await readClarifications(page, run)).questions[0];
  if (!revised) throw new Error('Expected the reopened mandatory conflict');
  await assumed
    .getByRole('button', { name: 'Перенести черновик в текущую ревизию', exact: true })
    .click();
  const factual = await fillAnswer(
    page,
    revised,
    'Записи хранятся не менее 30 дней; удаление через 7 дней отменено',
  );
  await factual.getByRole('button', { name: 'Сохранить ответ', exact: true }).click();
  await expect.poll(async () => (await runStatus(page, run)).status).toBe('completed');
  expect(new URL(page.url()).searchParams.get('run')).toBe(run);
  expect((await runStatus(page, run)).requests).toBe(requests + 1);
  const completed = await readClarifications(page, run);
  expect(completed.questions[0]?.status).toBe('answered');
  expect(completed.questions[0]?.revision).toBe(2);
  expect(completed.decisions).toHaveLength(2);
  expect(completed.decisions[0]).toMatchObject({
    kind: 'assumption',
    question_revision: 1,
    resolution: 'confirmed',
  });
  expect(completed.decisions[1]).toMatchObject({ kind: 'answer', question_revision: 2 });
  expect(completed.risks).toHaveLength(1);
  expect(completed.risks[0]?.status).toBe('closed');
  await factual
    .getByRole('link', { name: /^К связанному требованию · / })
    .and(page.locator(`a[href*="requirement=${question.requirement_ids[0]}"]`))
    .click();
  const requirement = page.getByRole('row').filter({
    hasText: 'Записи хранятся не менее 30 дней; удаление через 7 дней отменено',
  });
  await expect(requirement).toHaveCount(1);
  await expect(requirement).toContainText('Добавленное условие архитектора');
  await expect(requirement).not.toContainText('Временно принять удаление через 7 дней');
  await openAllQuestions(page);
  await expect(factual.getByRole('alert')).toHaveCount(0);
  await expect(
    factual.getByText('Временно принять удаление через 7 дней', { exact: true }),
  ).toBeVisible();
  await expect(factual.getByText('Допущение подтверждено', { exact: true })).toBeVisible();
  await expect(factual.getByText('Добавил архитектор', { exact: true })).toBeVisible();
  await factual.getByRole('link', { name: 'Риск A-07', exact: true }).click();
  await expect(risks).toContainText('Закрыт');
  await expect(risks).toContainText(reason);
});
