import { expect, test, type Page } from '@playwright/test';
import { createChat, input, send, waitForCompletedResponse } from './chat-helpers';

async function newTask(page: Page, name: string) {
  await page.getByRole('button', { name: /^Выбрать проект и задачу:/ }).click();
  await page.getByRole('button', { name: 'Новая задача', exact: true }).click();
  await page.getByRole('textbox', { name: 'Название задачи' }).fill(name);
  await page.getByRole('button', { name: 'Создать задачу', exact: true }).click();
  await expect(page).toHaveURL(/\/tasks\/[0-9a-f-]+$/);
  return new URL(page.url()).pathname;
}

async function openFreshTask(page: Page, name: string) {
  const original = page.url();
  const trigger = page.getByRole('button', { name: 'С чистого листа', exact: true });
  const dialog = page.getByRole('dialog', { name: 'Начать с чистого листа' });
  const title = dialog.getByRole('textbox', { name: 'Название задачи' });
  await trigger.press('Enter');
  await expect(title).toBeFocused();
  const position = await dialog.evaluate((element) => {
    const rect = element.getBoundingClientRect();
    return [
      Math.abs(rect.left + rect.right - window.innerWidth),
      Math.abs(rect.top + rect.bottom - window.innerHeight),
    ];
  });
  expect(Math.max(...position)).toBeLessThanOrEqual(2);
  await page.keyboard.press('Escape');
  await expect(trigger).toBeFocused();
  await trigger.press('Enter');
  await title.fill(name);
  await title.press('Enter');
  await expect(page).toHaveURL(
    (url) => url.href !== original && /\/tasks\/[0-9a-f-]+\/documents$/.test(url.pathname),
  );
  return new URL(page.url()).pathname.replace(/\/documents$/, '');
}

test('a provisioned project creates independent tasks and retains BRD and chat after reload', async ({
  page,
}, info) => {
  test.setTimeout(60000);
  await verifySettings(page);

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
  const second = await openFreshTask(page, `Вторая задача ${crypto.randomUUID()}`);
  expect(second).not.toBe(first);
  await expect(page.getByLabel('Новый документ', { exact: true })).toBeAttached();
  await expect(page.getByRole('button', { name: 'История версий rooms.md' })).toHaveCount(0);
  await page.goto(`${first}/documents`);
  await expect(page.getByRole('button', { name: 'История версий rooms.md' })).toBeVisible();
  const indicator = page.getByRole('link', { name: /Подключение модели: fake-chat/ });
  await indicator.click();
  await expect(page).toHaveURL(new RegExp(first + '/model-settings$'));
  await page.getByRole('button', { name: 'Назад', exact: true }).click();
  await expect(page).toHaveURL(new RegExp(first + '/documents$'));
  await expect(indicator).toBeFocused();
  const chat = await createChat(page);
  await input(page).fill('Непереданное сообщение первой задачи');
  await page.getByRole('link', { name: 'Настройки моделей', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Настройки моделей' })).toBeFocused();
  await page.goBack();
  await expect(page).toHaveURL(chat);
  await expect(input(page)).toHaveValue('Непереданное сообщение первой задачи');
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

async function verifySettings(page: Page) {
  const probes: string[] = [];
  page.on('request', (request) => {
    if (request.url().endsWith('/api/model/check')) probes.push(request.method());
  });
  await page.goto('/model-settings');
  const settings = page.getByRole('link', { name: 'Настройки моделей', exact: true });
  const connection = page.getByRole('region', { name: 'Подключение модели' });
  await expect(connection).toContainText('Тестовая модель');
  await page.reload();
  await expect(settings).toHaveAttribute('aria-current', 'page');
  await page.getByRole('link', { name: 'В рабочую область' }).click();
  const overview = page.getByRole('link', { name: 'Обзор проектирования', exact: true });
  await expect(overview).toHaveAttribute('aria-current', 'page');
  await expect(settings).not.toHaveAttribute('aria-current', 'page');
  await settings.press('Enter');
  await expect(settings).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('heading', { name: 'Настройки моделей' })).toBeFocused();
  const refreshed = page.waitForResponse(
    (r) => r.url().endsWith('/api/model/connection') && r.request().method() === 'GET',
  );
  await page.getByRole('button', { name: 'Обновить профиль' }).click();
  expect((await refreshed).ok()).toBe(true);
  await expect(connection).toContainText('Не проверено');
  expect(probes).toEqual([]);
  await connection.getByRole('button', { name: 'Проверить подключение' }).click();
  const result = connection.getByRole('status');
  await expect(result).toContainText('Чат: успешно');
  await expect(result).toContainText('Структурированный ответ: успешно');
  expect(probes).toEqual(['POST']);
  await page.getByRole('button', { name: 'Назад', exact: true }).click();
  await expect(overview).toHaveAttribute('aria-current', 'page');
  await expect(settings).toBeFocused();
}
