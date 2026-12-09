import { readFile } from 'node:fs/promises';
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { readClarifications, uploadAndAnalyze } from './clarification-helpers';

test('selected real answers become an authored supplement under the exact BRD version', async ({
  page,
}) => {
  test.setTimeout(90000);
  const { run, version } = await uploadAndAnalyze(page, 'incomplete');
  const view = await readClarifications(page, run);
  const question = view.questions.find((item) => item.status === 'open');
  if (!question) throw new Error('The incomplete BRD must produce an open question');
  const answer = await page.request.post(
    `/api/extractions/${run}/questions/${question.id}/answers`,
    {
      data: {
        operation_id: crypto.randomUUID(),
        expected_question_revision: question.revision,
        source_versions: [{ version_id: version.version_id, sha256: version.sha256 }],
        kind: 'answer',
        text: 'Сохранять архив 45 дней.',
        basis: 'Решение архитектора по политике хранения',
      },
    },
  );
  expect(answer.status()).toBe(200);
  await page.goto(`/questions?run=${run}&questions=all`);
  const entry = page.getByRole('link', { name: /Подготовить дополнение к BRD/ });
  await expect(entry).toHaveAttribute('href', new RegExp(`version=${version.version_id}`));
  await entry.click();
  const panel = page.getByRole('region', { name: 'Дополнения архитектора', exact: true });
  await panel.getByRole('checkbox').first().check();
  await panel.getByRole('button', { name: 'Подготовить дополнение', exact: true }).click();
  const editor = panel.getByRole('textbox', { name: 'Текст уточнения', exact: true });
  await expect(editor).toBeFocused();
  await editor.fill('Отменённое дополнение');
  await panel.getByRole('button', { name: 'Отмена', exact: true }).click();
  const path = `/api/document-versions/${version.version_id}`;
  expect(await (await page.request.get(`${path}/addendums`)).json()).toEqual([]);
  await panel.getByRole('button', { name: 'Подготовить дополнение', exact: true }).click();
  const text = 'Редакция архитектора: хранить архив 60 дней.\n\nОригинальные цитаты сохраняются.';
  await editor.fill(text);
  await panel.getByRole('button', { name: 'Сохранить дополнение', exact: true }).click();
  await expect(panel.locator('.addendum-text')).toHaveText(text);
  await page.reload();
  await expect(panel.locator('.addendum-text')).toHaveText(text);
  await expect(panel.locator('.saved-addendum')).toHaveCount(1);
  const original = await readFile(
    new URL('../../docs/examples/pr3/reporting-system-incomplete.md', import.meta.url),
  );
  expect(await (await page.request.get(`${path}/content`)).body()).toEqual(original);
  await expect(page.getByRole('table', { name: /Табличный фрагмент/ }).first()).toBeVisible();
  for (const width of [1440, 390, 360]) {
    await page.setViewportSize({ width, height: width === 1440 ? 900 : 844 });
    for (const theme of ['light', 'dark']) {
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      await expect(panel.locator('.addendum-text')).toHaveText(text);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
      );
      await panel.getByRole('checkbox').first().focus();
      await page.keyboard.press('Space');
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    }
  }
});
