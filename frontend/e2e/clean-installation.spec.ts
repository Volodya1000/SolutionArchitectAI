import { expect, test, type Page } from '@playwright/test';
import { createChat, send, waitForCompletedResponse } from './chat-helpers';

async function newTask(page: Page, name: string) {
  await page.getByRole('button', { name: /^Выбрать проект и задачу:/ }).click();
  await page.getByRole('button', { name: 'Новая задача', exact: true }).click();
  await page.getByRole('textbox', { name: 'Название задачи' }).fill(name);
  await page.getByRole('button', { name: 'Создать задачу', exact: true }).click();
  await expect(page).toHaveURL(/\/tasks\/[0-9a-f-]+$/);
  return new URL(page.url()).pathname;
}

test('a provisioned project creates independent tasks and retains BRD and chat after reload', async ({
  page,
}, info) => {
  test.setTimeout(60000);
  await page.goto('/');
  const first = await newTask(page, `Первая задача ${crypto.randomUUID()}`);
  await page.getByRole('link', { name: 'Документы', exact: true }).click();
  await page.getByLabel('Новый документ', { exact: true }).setInputFiles({
    name: 'rooms.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from('# Переговорные\nСистема должна бронировать переговорные комнаты.\n'),
  });
  await page.getByRole('button', { name: 'Загрузить документ', exact: true }).click();
  await expect(
    page.getByText('Версия сохранена. Ранее загруженные версии доступны в истории.'),
  ).toBeVisible();
  const second = await newTask(page, `Вторая задача ${crypto.randomUUID()}`);
  expect(second).not.toBe(first);
  await page.getByRole('link', { name: 'Документы', exact: true }).click();
  await expect(page.getByRole('button', { name: 'История версий rooms.md' })).toHaveCount(0);
  await page.goto(`${first}/documents`);
  await expect(page.getByRole('button', { name: 'История версий rooms.md' })).toBeVisible();
  await page.locator('summary').filter({ hasText: 'fake-chat' }).click();
  const connection = page.getByRole('region', { name: 'Подключение модели' });
  await expect(connection).toContainText('Fake');
  await connection.getByRole('button', { name: 'Разрешить до 2 запросов и проверить' }).click();
  await expect(connection.getByRole('status')).toContainText('Чат: успешно. JSON: успешно.');
  await page.locator('summary').filter({ hasText: 'fake-chat' }).click();
  const chat = await createChat(page);
  await send(page, 'История первой задачи после установки');
  await waitForCompletedResponse(page);
  await page.reload();
  await expect(page.getByRole('region', { name: 'История сообщений' })).toContainText(
    'История первой задачи после установки',
  );
  await info.attach('clean-installation', {
    body: JSON.stringify({ first, second, chat }),
    contentType: 'application/json',
  });
});
