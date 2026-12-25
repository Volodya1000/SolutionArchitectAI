import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { openAnalysisDetails } from './clarification-helpers';
import { cleanTask } from './design-helpers';

test('immutable BRD versions produce a persisted A-01 registry with exact source navigation', async ({
  page,
}) => {
  const name = `BRD-${crypto.randomUUID()}.md`;
  const original =
    '# Сервис отчётности\n\n## Требования\nСистема должна сохранять отчёты.\nПользователь должен скачивать отчёт в CSV.\n';
  await page.goto('/documents');
  await page
    .getByLabel('Новый документ', { exact: true })
    .setInputFiles({ name, mimeType: 'text/markdown', buffer: Buffer.from(original) });
  await page.getByRole('button', { name: 'Загрузить документ', exact: true }).click();
  await expect(
    page.getByText('Версия сохранена. Ранее загруженные версии доступны в истории.'),
  ).toBeVisible();
  await page.getByRole('button', { name: `История версий ${name}` }).click();
  const versions = page.getByRole('table', { name: `Версии ${name}` });
  const oldLink = versions.getByRole('link').first();
  const oldUrl = await oldLink.getAttribute('href');
  expect(oldUrl).toBeTruthy();
  if (!oldUrl) throw new Error('The saved version must be addressable');
  const versionId = new URL(oldUrl, page.url()).searchParams.get('version');
  expect(versionId).toBeTruthy();
  await expect(page.locator('input[type="file"]')).toHaveCount(1);
  const destination = page.getByRole('combobox', { name: 'Куда загрузить файл' });
  await expect(destination).toHaveValue('');
  await page.getByRole('button', { name: `Добавить версию ${name}` }).click();
  await expect(destination).toBeFocused();
  await expect(destination.locator('option:checked')).toHaveText(`Новая версия · ${name}`);
  const fileId = await destination.inputValue();
  await page.getByLabel(`Новая редакция ${name}`, { exact: true }).setInputFiles({
    name,
    mimeType: 'text/markdown',
    buffer: Buffer.from('# Новая редакция\nСистема должна архивировать отчёты.\n'),
  });
  await page.getByRole('button', { name: 'Загрузить редакцию', exact: true }).click();
  await expect(versions.getByRole('link')).toHaveCount(2);
  const storedOriginal = await page.request.get(`/api/document-versions/${versionId}/content`);
  expect(storedOriginal.ok()).toBe(true);
  expect(await storedOriginal.text()).toBe(original);
  await versions.getByRole('checkbox', { name: `Анализировать ${name} · v1` }).check();
  await page.getByText('Уточнить анализ', { exact: true }).click();
  await page
    .getByRole('textbox', { name: 'На что обратить внимание (необязательно)' })
    .fill('Требования сервиса отчётности');
  await page.getByRole('button', { name: 'Извлечь требования', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Требования', level: 1 })).toBeVisible();
  await openAnalysisDetails(page, 'Извлечение завершено');
  const registry = page.getByRole('table', { name: 'Кандидаты требований' });
  await expect(registry.getByRole('row')).not.toHaveCount(1);
  await expect(page.getByText('Весь текст документа обработан.')).toBeVisible();
  const registryUrl = page.url();
  const evidence = registry.getByRole('link', { name: /^Открыть цитату(?: ·|$)/ }).first();
  await expect(evidence).toHaveAttribute('href', new RegExp(`version=${versionId}&fragment=`));
  // An already-open registry must still resolve the same citation after
  // another session archives just its source version.
  const archived = await page.request.put(
    `/api/documents/${fileId}/versions/${versionId}/archive`,
    {
      data: { archived: true },
    },
  );
  expect(archived.ok()).toBe(true);
  await evidence.click();
  const quote = page.getByRole('dialog', { name: 'Цитата из документа' });
  await expect(quote).toBeVisible();
  await expect(page).toHaveURL(registryUrl);
  await quote.getByRole('link', { name: 'Открыть в документе' }).click();
  await expect(page.getByRole('region', { name: `${name} · v1` })).toBeVisible();
  await expect(page.getByRole('region', { name: `${name} · v1` })).toContainText(
    'Система должна сохранять отчёты.',
  );
  await page.goto(registryUrl);
  await openAnalysisDetails(page, 'Извлечение завершено');
  await expect(
    registry.getByRole('link', { name: /^Открыть цитату(?: ·|$)/ }).first(),
  ).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test('document workspace remains keyboard accessible in narrow dark layout', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/documents');
  await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption('dark');
  await expect(page.getByLabel('Новый документ', { exact: true })).toBeVisible();
  await page.getByText('Уточнить анализ', { exact: true }).click();
  await page.getByRole('textbox', { name: 'На что обратить внимание (необязательно)' }).focus();
  await expect(
    page.getByRole('textbox', { name: 'На что обратить внимание (необязательно)' }),
  ).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test('a document can be selected and analyzed with history and optional clarification collapsed', async ({
  page,
}) => {
  const name = `Latest-${crypto.randomUUID()}.txt`;
  await page.goto('/documents');
  const start = page.getByRole('button', { name: 'Извлечь требования', exact: true });
  await expect(start).toBeDisabled();
  await expect(
    page.getByText('Выберите документы для анализа с помощью флажков в списке выше.'),
  ).toBeVisible();
  await page.getByLabel('Новый документ', { exact: true }).setInputFiles({
    name,
    mimeType: 'text/plain',
    buffer: Buffer.from('Система должна сохранять отчёты.'),
  });
  await page.getByRole('button', { name: 'Загрузить документ', exact: true }).click();
  const latest = page.getByRole('checkbox', { name: `Выбрать последнюю версию ${name}` });
  await latest.check();
  await expect(page.getByRole('button', { name: `История версий ${name}` })).toHaveAttribute(
    'aria-expanded',
    'false',
  );
  await expect(page.getByLabel('На что обратить внимание (необязательно)')).not.toBeVisible();
  await expect(start).toBeEnabled();
  await start.click();
  await openAnalysisDetails(page, 'Извлечение завершено');
  const row = page.getByRole('table', { name: 'Кандидаты требований' }).getByRole('row').nth(1);
  await expect(row.getByText('Оригинал цитаты', { exact: true })).toHaveCount(0);
  await row
    .getByRole('link', { name: /^Открыть цитату/ })
    .first()
    .click();
  const quote = page.getByRole('dialog', { name: 'Цитата из документа' });
  await expect(quote.getByText('Система должна сохранять отчёты.', { exact: true })).toHaveCount(1);
  await quote.getByRole('link', { name: 'Открыть в документе' }).click();
  await expect(page.locator('.selected-fragment')).toBeVisible();
  await page.getByText('Технические сведения об источнике', { exact: true }).click();
  await expect(page.getByText(/SHA-256/).first()).toBeVisible();
  await page.getByRole('link', { name: 'Вернуться к требованию' }).click();
  await expect(row).toBeFocused();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test('archiving a version and its BRD keeps the history accessible on a narrow screen', async ({
  page,
}) => {
  const name = 'Архив-' + crypto.randomUUID() + '.md';
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const history = button('История версий ' + name);
  const dialog = page.getByRole('dialog');
  const title = page.getByRole('heading', { name, exact: true });
  const bytes = Buffer.from('# Источник\nСистема должна сохранять отчёты.');
  await page.setViewportSize({ width: 360, height: 780 });
  const task = await cleanTask(page);
  const address = '/tasks/' + task.task_id + '/documents';
  await page.goto(address);
  await page.getByLabel('Новый документ', { exact: true }).setInputFiles({
    name,
    mimeType: 'text/markdown',
    buffer: bytes,
  });
  await button('Загрузить документ').click();
  await button('Добавить версию ' + name).click();
  await page.getByLabel('Новая редакция ' + name).setInputFiles({
    name,
    mimeType: 'text/markdown',
    buffer: Buffer.from('# Обновление\nСистема должна сохранять отчёты 30 дней.'),
  });
  await button('Загрузить редакцию').click();
  await expect(
    page.getByText('Версия сохранена. Ранее загруженные версии доступны в истории.'),
  ).toBeVisible();
  await history.click();
  const versions = page.getByRole('table', { name: 'Версии ' + name });
  const first = versions.getByLabel('Анализировать ' + name + ' · v1');
  const second = versions.getByLabel('Анализировать ' + name + ' · v2');
  await first.check();
  await second.check();
  const v1 = versions.getByRole('link', { name: name + ' · v1' });
  const source = await v1.getAttribute('href');
  if (!source) throw new Error('Missing version link');
  expect(new URL(source, page.url()).pathname).toBe(address);
  const archiveV1 = button('Архивировать ' + name + ' · v1');
  await archiveV1.click();
  await expect(dialog).toContainText(name + ' · v1');
  await expect(button('Отмена')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(archiveV1).toBeFocused();
  await expect(first).toBeChecked();
  await archiveV1.click();
  await button('В архив').click();
  await expect(first).toBeDisabled();
  await expect(first).not.toBeChecked();
  await expect(second).toBeChecked();
  await expect(v1).toHaveAttribute('href', source);
  await expect(button('Восстановить ' + name + ' · v1')).toBeFocused();
  expect(
    await versions.evaluate((table) => table.getBoundingClientRect().right <= innerWidth),
  ).toBe(true);
  await button('Архивировать документ ' + name).click();
  await expect(dialog).toContainText(/Все версии/);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await button('В архив').click();
  const archive = page.getByRole('button', { name: /^Архив документов/ });
  await expect(archive).toBeFocused();
  await expect(title).not.toBeVisible();
  await expect(page.getByText('Выбрано версий: 0.')).toBeVisible();
  await archive.click();
  await history.click();
  await expect(v1).toHaveAttribute('href', source);
  await v1.click();
  await expect(page).toHaveURL(new URL(source, page.url()).href);
  const original = page.getByRole('region', { name: name + ' · v1' });
  await expect(original).toContainText('Система должна сохранять отчёты.');
  const download = await original
    .getByRole('link', { name: 'Скачать оригинал' })
    .getAttribute('href');
  if (!download) throw new Error('Missing download link');
  expect(download).toContain('/api/tasks/' + task.task_id + '/document-versions/');
  expect(await (await page.request.get(download)).body()).toEqual(bytes);
  await page.getByRole('link', { name: 'Все документы' }).click();
  await archive.click();
  await history.click();
  await expect(first).toBeDisabled();
  await expect(second).toBeDisabled();
  await button('Восстановить документ ' + name).click();
  await button('Восстановить').click();
  await expect(title).toBeFocused();
  await history.click();
  await expect(first).toBeDisabled();
  await expect(second).toBeEnabled();
  await expect(second).not.toBeChecked();
  await button('Восстановить ' + name + ' · v1').click();
  await button('Восстановить').click();
  await expect(first).toBeEnabled();
  await expect(first).not.toBeChecked();
  await expect(v1).toHaveAttribute('href', source);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});
