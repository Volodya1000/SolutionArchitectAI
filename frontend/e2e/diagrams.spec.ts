import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';
import { z } from 'zod';
import {
  zChatView,
  zDiagramView,
  zPublicationResult,
  zTaskArchitectureStatus,
} from '../src/shared/api/generated/zod.gen';

const task = '10000000-0000-4000-8000-000000000002';
const component = '50000000-0000-4000-8000-000000000001';
const root = `/api/tasks/${task}`;

test('real model diagrams retain old and newly published names across reload', async ({ page }) => {
  test.skip(
    process.env['STAGE5_DISPOSABLE_RUNTIME'] !== '1',
    'Requires an explicitly prepared disposable runtime',
  );
  await page.setViewportSize({ width: 1440, height: 1400 });
  const chats = z.array(zChatView).parse(await (await page.request.get('/api/chats')).json());
  if (!chats.some((item) => item.title === 'Демонстрация PlantUML'))
    throw new Error('Run tools.diagram_demo prepare in the isolated runtime first');
  const chat = zChatView.parse(
    await (await page.request.post('/api/chats', { data: { title: 'Приёмка PlantUML' } })).json(),
  );
  await page.goto(`/chats/${chat.id}`);
  await page.getByRole('button', { name: 'Показать схему модели' }).click();
  const revisions = page.getByRole('combobox', { name: 'Редакция' });
  await expect(revisions.getByRole('option', { name: /Публикация черновика №1/ })).toHaveCount(1);
  await revisions.selectOption({
    label:
      (await revisions.getByRole('option', { name: /Публикация черновика №1/ }).textContent()) ??
      '',
  });
  await page
    .getByRole('combobox', { name: 'Представление' })
    .selectOption({ label: 'Потоки данных отчётности' });
  const firstResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/chats/${chat.id}/diagrams`) &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Добавить схему в чат' }).click();
  const first = zDiagramView.parse(await (await firstResponse).json());
  const oldCard = page.getByRole('region', {
    name: 'Схема: Потоки данных отчётности',
    exact: true,
  });
  await expect(oldCard.getByRole('img')).toBeVisible();
  await expect
    .poll(() => oldCard.getByRole('img').evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBeGreaterThan(0);
  await oldCard.getByRole('button', { name: 'Увеличить схему' }).focus();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  await dialog.getByRole('slider').focus();
  await page.keyboard.press('ArrowRight');
  await expect(dialog.getByRole('slider')).toHaveValue('125');
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();
  await expect(oldCard.getByRole('button', { name: 'Увеличить схему' })).toBeFocused();
  for (const format of ['.puml', 'SVG']) {
    const downloaded = page.waitForEvent('download');
    await oldCard.getByRole('link', { name: `Скачать ${format}` }).click();
    const download = await downloaded;
    const path = await download.path();
    if (!path) throw new Error('Download missing');
    const text = await readFile(path, 'utf8');
    expect(text).toContain(format === '.puml' ? first.projection.puml : '<ns0:svg');
    expect(await download.failure()).toBeNull();
  }
  await page
    .getByRole('combobox', { name: 'Представление' })
    .selectOption({ label: 'Взаимодействия отчётности' });
  await page.getByRole('button', { name: 'Добавить схему в чат' }).click();
  await expect(
    page.getByRole('region', { name: 'Схема: Взаимодействия отчётности', exact: true }),
  ).toBeVisible();
  const renamed = await page.request.post(root + '/architecture-draft/commands', {
    data: {
      expected_version: 1,
      commands: [{ kind: 'rename_object', object_id: component, name: 'Сервис новой отчётности' }],
    },
  });
  expect(renamed.ok()).toBe(true);
  const status = zTaskArchitectureStatus.parse(
    await (await page.request.get(root + '/architecture')).json(),
  );
  const published = await page.request.post(root + '/architecture/publications', {
    data: {
      operation_id: crypto.randomUUID(),
      draft_version: 2,
      expected_head: status.binding.head_sha,
      reason: 'Приёмка схем в браузере',
    },
  });
  expect(published.ok()).toBe(true);
  const publication = zPublicationResult.parse(await published.json());
  await page.getByRole('button', { name: 'Обновить редакции' }).click();
  await revisions.selectOption({
    label:
      (await revisions.getByRole('option', { name: /Публикация черновика №2/ }).textContent()) ??
      '',
  });
  await page
    .getByRole('combobox', { name: 'Представление' })
    .selectOption({ label: 'Потоки данных отчётности' });
  await page.getByRole('button', { name: 'Добавить схему в чат' }).click();
  await expect(
    page.getByRole('region', { name: 'Схема: Потоки данных отчётности', exact: true }),
  ).toHaveCount(2);
  await page.reload();
  const cards = page.getByRole('region', { name: 'Схема: Потоки данных отчётности', exact: true });
  await expect(cards).toHaveCount(2);
  await cards
    .first()
    .getByText(/Объекты и отношения/)
    .click();
  await cards.first().getByRole('searchbox').fill('N1');
  await expect(cards.first().getByText('N1: Сервис отчётности', { exact: true })).toBeVisible();
  await expect(cards.first().getByText(component, { exact: true })).toBeVisible();
  await cards
    .last()
    .getByText(/Объекты и отношения/)
    .click();
  await cards.last().getByRole('searchbox').fill('N1');
  await expect(
    cards.last().getByText('N1: Сервис новой отчётности', { exact: true }),
  ).toBeVisible();
  await expect(cards.last().getByText(component, { exact: true })).toBeVisible();
  for (const theme of ['light', 'dark', 'system']) {
    await page.getByRole('combobox', { name: 'Тема' }).selectOption(theme);
    await expect(cards.last().locator('.diagram-canvas')).toHaveCSS(
      'background-color',
      'rgb(255, 255, 255)',
    );
    await expect(cards.last().getByRole('img')).toBeVisible();
  }
  const old = zDiagramView.parse(
    await (await page.request.get(`${root}/diagrams/${first.message_id}`)).json(),
  );
  expect(old).toEqual(first);
  const finalStatus = zTaskArchitectureStatus.parse(
    await (await page.request.get(root + '/architecture')).json(),
  );
  expect(finalStatus.binding.head_sha).toBe(publication.commit_sha);
  expect(finalStatus.published_draft_version).toBe(2);
  await cards
    .first()
    .getByText(/Объекты и отношения/)
    .click();
  await cards
    .last()
    .getByText(/Объекты и отношения/)
    .click();
  await page.getByRole('combobox', { name: 'Тема' }).selectOption('light');
  await cards.last().scrollIntoViewIfNeeded();
  await page.screenshot({
    path: process.env['STAGE5_SCREENSHOT_PATH'] ?? 'test-results/stage5-chat.png',
    fullPage: true,
  });
});
