import { readFile } from 'node:fs/promises';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { z } from 'zod';
import {
  zChatView,
  zChatSnapshot,
  zDiagramView,
  zGitDiagramSourceOutput,
  zPublicationResult,
  zTaskArchitectureStatus,
} from '../src/shared/api/generated/zod.gen';

const task = '10000000-0000-4000-8000-000000000002';
const component = '50000000-0000-4000-8000-000000000001';
const root = `/api/tasks/${task}`;

async function checkViewer(page: Page, card: Locator) {
  const expand = card.getByRole('button', { name: 'Развернуть схему' });
  await expand.focus();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog');
  const increase = dialog.getByRole('button', { name: 'Увеличить масштаб' });
  const decrease = dialog.getByRole('button', { name: 'Уменьшить масштаб' });
  const scale = dialog.getByRole('status', { name: 'Текущий масштаб' });
  const slider = dialog.getByRole('slider');
  await expect(dialog).toBeVisible();
  await increase.click();
  await expect(scale).toHaveText('125%');
  await decrease.click();
  await expect(scale).toHaveText('100%');
  await slider.focus();
  await page.keyboard.press('Home');
  await expect(scale).toHaveText('50%');
  await expect(decrease).toBeDisabled();
  await page.keyboard.press('End');
  await expect(scale).toHaveText('300%');
  await expect(increase).toBeDisabled();
  await decrease.focus();
  await page.keyboard.press('Space');
  await expect(scale).toHaveText('275%');
  await increase.focus();
  await page.keyboard.press('Enter');
  await expect(scale).toHaveText('300%');
  const viewport = page.viewportSize();
  await page.setViewportSize({ width: 360, height: 844 });
  await expect(dialog).toBeVisible();
  await expect(scale).toHaveText('300%');
  const canvas = dialog.getByRole('region', { name: 'Прокрутка увеличенной схемы' });
  await expect
    .poll(() => canvas.evaluate((el) => el.scrollWidth - el.clientWidth))
    .toBeGreaterThan(0);
  await expect.poll(() => dialog.evaluate((el) => el.scrollHeight - el.clientHeight)).toBe(0);
  await canvas.focus();
  await expect(canvas).toBeFocused();
  await page.keyboard.press('ArrowRight');
  await expect.poll(() => canvas.evaluate((el) => el.scrollLeft)).toBeGreaterThan(0);
  await dialog.getByRole('button', { name: 'Сбросить масштаб' }).focus();
  await page.keyboard.press('Enter');
  await expect(scale).toHaveText('100%');
  await expect(slider).toHaveValue('100');
  await slider.focus();
  await page.keyboard.press('ArrowRight');
  await expect(scale).toHaveText('125%');
  await page.keyboard.press('ArrowLeft');
  await expect(scale).toHaveText('100%');
  const close = dialog.getByRole('button', { name: 'Закрыть схему' });
  await close.focus();
  await page.keyboard.press('Shift+Tab');
  await expect(canvas).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(close).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();
  await expect(expand).toBeFocused();
  await expect(expand).toBeInViewport();
  if (viewport) await page.setViewportSize(viewport);
}

async function checkThemes(page: Page, cards: Locator) {
  for (const theme of ['light', 'dark', 'system']) {
    await page.emulateMedia({ colorScheme: 'dark' });
    await page.getByRole('combobox', { name: 'Тема' }).selectOption(theme);
    await expect(page.locator('html')).toHaveClass(theme === 'light' ? '' : 'dark');
    await expect(cards.last().locator('.diagram-canvas')).toHaveCSS(
      'background-color',
      'rgb(255, 255, 255)',
    );
    await expect(cards.last().getByRole('img')).toBeVisible();
    expect((await new AxeBuilder({ page }).include('.diagram-card').analyze()).violations).toEqual(
      [],
    );
  }
  await page.emulateMedia({ colorScheme: 'light' });
  await expect(page.locator('html')).not.toHaveClass('dark');
}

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
  await page.getByRole('button', { name: 'Выбрать схему' }).click();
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
  await page.getByRole('button', { name: 'Добавить в историю чата' }).click();
  const first = zDiagramView.parse(await (await firstResponse).json());
  const svg = await page.request.get(`${root}/diagrams/${first.message_id}/files/svg`);
  expect(svg.ok()).toBe(true);
  expect(svg.headers()['content-type']).toBe('image/svg+xml');
  expect(svg.headers()['cache-control']).toBe('private, no-store');
  expect(svg.headers()['content-security-policy']).toBe(
    "default-src 'none'; style-src 'unsafe-inline'; sandbox",
  );
  expect(
    svg
      .headersArray()
      .filter((header) => header.name.toLowerCase() === 'x-content-type-options')
      .map((header) => header.value),
  ).toEqual(['nosniff']);
  const oldCard = page.getByRole('figure', {
    name: 'Схема: Потоки данных отчётности',
  });
  await expect(oldCard.getByRole('img')).toBeVisible();
  await expect
    .poll(() => oldCard.getByRole('img').evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBeGreaterThan(0);
  const viewWrites: string[] = [];
  const recordWrite = (request: import('@playwright/test').Request) => {
    if (request.method() !== 'GET' && /\/(runs|publications)(\/|$)/.test(request.url()))
      viewWrites.push(request.url());
  };
  page.on('request', recordWrite);
  await checkViewer(page, oldCard);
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
  expect(viewWrites).toEqual([]);
  page.off('request', recordWrite);
  await page
    .getByRole('combobox', { name: 'Представление' })
    .selectOption({ label: 'Взаимодействия отчётности' });
  await page.getByRole('button', { name: 'Добавить в историю чата' }).click();
  await expect(
    page.getByRole('figure', { name: 'Схема: Взаимодействия отчётности' }),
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
  await page.getByRole('button', { name: 'Добавить в историю чата' }).click();
  await expect(page.getByRole('figure', { name: 'Схема: Потоки данных отчётности' })).toHaveCount(
    2,
  );
  await page.reload();
  page.on('request', recordWrite);
  const cards = page.getByRole('figure', { name: 'Схема: Потоки данных отчётности' });
  await expect(cards).toHaveCount(2);
  await expect(page.getByText(/Проекция модели:/)).toHaveCount(0);
  await expect(page.getByText('ПРОЕКЦИЯ ПРОВЕРЕННОГО СНИМКА')).toHaveCount(0);
  const firstPin = zGitDiagramSourceOutput.parse(first.source);
  await expect(cards.first().getByText('Git-редакция', { exact: true }).first()).toBeVisible();
  await expect(cards.last().getByText('Git-редакция', { exact: true }).first()).toBeVisible();
  const fullPin = cards.first().getByText(`Git SHA: ${firstPin.sha}`, { exact: true });
  await expect(fullPin).toBeHidden();
  await cards.first().getByText('Диагностика для разработчика', { exact: true }).click();
  const publishedPin = cards
    .last()
    .getByText(`Git SHA: ${publication.commit_sha}`, { exact: true });
  await expect(publishedPin).toBeHidden();
  await cards.last().getByText('Диагностика для разработчика', { exact: true }).click();
  await expect(publishedPin).toBeVisible();
  expect(publication.commit_sha).not.toBe(firstPin.sha);
  await cards.last().getByText('Диагностика для разработчика', { exact: true }).click();
  await expect(fullPin).toBeVisible();
  await cards.first().getByText('Диагностика для разработчика', { exact: true }).click();
  await cards
    .first()
    .getByText(/Объекты и отношения/)
    .click();
  await cards.first().getByRole('searchbox').fill('N1');
  await expect(cards.first().getByText('Сервис отчётности', { exact: true })).toBeVisible();
  await expect(cards.first().getByText(component, { exact: true })).toBeHidden();
  await cards.first().getByText('Диагностика для разработчика', { exact: true }).click();
  await expect(cards.first().getByText(component, { exact: true })).toBeVisible();
  await cards.first().getByText('Диагностика для разработчика', { exact: true }).click();
  await cards
    .last()
    .getByText(/Объекты и отношения/)
    .click();
  await cards.last().getByRole('searchbox').fill('N1');
  await expect(cards.last().getByText('Сервис новой отчётности', { exact: true })).toBeVisible();
  await expect(cards.last().getByText(component, { exact: true })).toBeHidden();
  await cards.last().getByText('Диагностика для разработчика', { exact: true }).click();
  await expect(cards.last().getByText(component, { exact: true })).toBeVisible();
  await cards.last().getByText('Диагностика для разработчика', { exact: true }).click();
  await expect(
    cards
      .first()
      .getByRole('region', { name: /Прокрутка схемы.*Публикация черновика №1.*Сообщение №1/ }),
  ).toBeVisible();
  await expect(
    cards
      .last()
      .getByRole('region', { name: /Прокрутка схемы.*Публикация черновика №2.*Сообщение №3/ }),
  ).toBeVisible();
  await checkThemes(page, cards);
  const old = zDiagramView.parse(
    await (await page.request.get(`${root}/diagrams/${first.message_id}`)).json(),
  );
  expect(old).toEqual(first);
  const finalStatus = zTaskArchitectureStatus.parse(
    await (await page.request.get(root + '/architecture')).json(),
  );
  expect(finalStatus.binding.head_sha).toBe(publication.commit_sha);
  expect(finalStatus.published_draft_version).toBe(2);
  const history = zChatSnapshot.parse(
    await (await page.request.get(`/api/chats/${chat.id}`)).json(),
  );
  expect(history.runs).toEqual([]);
  expect(viewWrites).toEqual([]);
  await cards
    .first()
    .getByText(/Объекты и отношения/)
    .click();
  await cards
    .last()
    .getByText(/Объекты и отношения/)
    .click();
  await page.getByRole('combobox', { name: 'Тема' }).selectOption('light');
  await page.setViewportSize({ width: 1440, height: 2000 });
  await cards.last().scrollIntoViewIfNeeded();
  await cards.last().screenshot({
    path: process.env['STAGE5_CARD_SCREENSHOT_PATH'] ?? 'test-results/stage5-card.png',
  });
  await page.screenshot({
    path: process.env['STAGE5_SCREENSHOT_PATH'] ?? 'test-results/stage5-chat.png',
    fullPage: true,
  });
});
