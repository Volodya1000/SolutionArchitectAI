import { readFile } from 'node:fs/promises';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { z } from 'zod';
import { checkDiagramHelpReturn } from './diagram-help-helpers';
import { zDiagramChoice, zDiagramViews, zModelView } from '../src/shared/api/generated/zod.gen';

const taskId = process.env['STAGE5_TASK_ID'] ?? '10000000-0000-4000-8000-000000000002';
const root = `/api/tasks/${taskId}`;
const taskRoot = root.replace(/^\/api/, '');
const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});

test('model workspace keeps snapshot identity, readable local canvas and keyboard navigation across viewports', async ({
  page,
  context,
}) => {
  test.skip(
    process.env['STAGE5_DISPOSABLE_RUNTIME'] !== '1',
    'Requires an isolated prepared model',
  );
  test.setTimeout(120000);
  const choices = z
    .array(zDiagramChoice)
    .parse(await (await page.request.get(root + '/diagram-sources')).json());
  const source = choices[0]?.source;
  if (!source) throw new Error('Prepared model snapshot missing');
  const views = zDiagramViews.parse(
    await (await page.request.post(root + '/diagram-views', { data: source })).json(),
  ).views;
  const firstView = views[0];
  if (!firstView) throw new Error('Prepared model view missing');
  const current = zModelView.parse(
    await (
      await page.request.post(root + '/model-view', { data: { source, view_id: firstView.id } })
    ).json(),
  );
  expect(current.svg).not.toMatch(/>[NE][0-9]+:/);
  expect(current.projection.puml).not.toMatch(/(?:"|: )[NE][0-9]+:/);
  const before = (await (await page.request.get(root + '/architecture')).json()) as unknown;
  const beforeDraft = (await (
    await page.request.get(root + '/architecture-draft')
  ).json()) as unknown;
  const writes: string[] = [];
  page.on('request', (request) => {
    if (
      request.method() !== 'GET' &&
      /\/(architecture-draft|publications|chats|runs)(\/|$)/.test(request.url())
    )
      writes.push(request.url());
  });
  const query = new URLSearchParams({ snapshot: JSON.stringify(source), view: firstView.id });
  await page.goto(taskRoot + '/model?' + query.toString());
  await expect(page.getByRole('region', { name: firstView.name, exact: true })).toBeVisible();
  await checkLayouts(page);
  const canvas = page.getByRole('region', { name: 'Прокрутка увеличенной схемы' });
  await page.getByRole('button', { name: '100%', exact: true }).click();
  await canvas.focus();
  await page.keyboard.press('+');
  await expect(page.getByRole('status', { name: 'Текущий масштаб' })).toHaveText('125%');
  await canvas.dispatchEvent('wheel', { ctrlKey: true, deltaY: -100 });
  await expect(page.getByRole('status', { name: 'Текущий масштаб' })).toHaveText('150%');
  await canvas.dispatchEvent('wheel', { metaKey: true, deltaY: 100 });
  await expect(page.getByRole('status', { name: 'Текущий масштаб' })).toHaveText('125%');
  await page.keyboard.press('ArrowRight');
  await expect.poll(() => canvas.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);
  await page.keyboard.press('0');
  await expect(page.getByRole('status', { name: 'Текущий масштаб' })).toHaveText('100%');
  await checkDiagramHelpReturn(
    page,
    page.getByRole('region', { name: firstView.name, exact: true }),
  );
  await checkDialogKeyboard(page, firstView.name);
  await page.getByRole('button', { name: 'Код PlantUML', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Исходник PlantUML' })).toHaveText(
    current.projection.puml,
  );
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.getByRole('button', { name: 'Копировать PlantUML' }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(current.projection.puml);
  await page.getByRole('button', { name: 'Вернуться к схеме', exact: true }).click();
  for (const [label, content] of [
    ['Скачать SVG', current.svg],
    ['Скачать .puml', current.projection.puml],
  ] as const) {
    const downloading = page.waitForEvent('download');
    await page.getByRole('link', { name: label, exact: true }).click();
    const downloaded = await downloading;
    const path = await downloaded.path();
    if (!path) throw new Error('Snapshot download missing');
    expect(await readFile(path, 'utf8')).toBe(content);
  }
  const shared = current.objects.find((entry) =>
    entry.usages.some((usage) => usage.view_id !== firstView.id),
  );
  if (!shared) throw new Error('Shared object missing');
  const target = shared.usages.find((usage) => usage.view_id !== firstView.id)!;
  await page.getByRole('button', { name: shared.object.name, exact: true }).click();
  const objectDialog = page.getByRole('dialog', { name: shared.object.name, exact: true });
  await expect(objectDialog.getByText(shared.object.id, { exact: true })).toBeHidden();
  await objectDialog.getByText('Технические сведения объекта', { exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(objectDialog.getByText(shared.object.id, { exact: true })).toBeVisible();
  await objectDialog.getByRole('button', { name: target.view_name, exact: true }).click();
  await expect(page.getByRole('region', { name: target.view_name, exact: true })).toBeVisible();
  await page.getByRole('dialog').getByText('Технические сведения объекта', { exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog').getByText(shared.object.id, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Закрыть свойства' }).click();
  await page
    .getByRole('group', { name: 'Представление модели' })
    .getByRole('button')
    .filter({ hasText: firstView.name })
    .click();
  await expect(page.getByRole('region', { name: firstView.name, exact: true })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole('region', { name: target.view_name, exact: true })).toBeVisible();
  await page.goForward();
  await expect(page.getByRole('region', { name: firstView.name, exact: true })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole('region', { name: target.view_name, exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('region', { name: target.view_name, exact: true })).toBeVisible();
  expect(new URL(page.url()).searchParams.get('snapshot')).toBe(JSON.stringify(source));
  expect(new URL(page.url()).pathname).toBe(taskRoot + '/model');
  expect(writes).toEqual([]);
  expect(await (await page.request.get(root + '/architecture')).json()).toEqual(before);
  expect(await (await page.request.get(root + '/architecture-draft')).json()).toEqual(beforeDraft);
});

async function checkLayouts(page: Page) {
  for (const width of [1440, 1280, 390, 360]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.getByRole('combobox', { name: 'Тема' }).selectOption(theme);
      await expect(page.locator('html')).toHaveClass(theme === 'light' ? '' : 'dark');
      const workspace = page.getByRole('region', { name: 'Модель и схемы' });
      const box = await workspace.boundingBox();
      expect(box).not.toBeNull();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(width);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      const canvas = workspace.getByRole('region', { name: 'Прокрутка увеличенной схемы' });
      await expect(canvas).toHaveCSS('background-color', 'rgb(255, 255, 255)');
      const image = canvas.getByRole('img');
      await expect
        .poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth))
        .toBeGreaterThan(0);
      const dimensions = await image.evaluate((element: HTMLImageElement) => ({
        rendered: element.getBoundingClientRect().width,
        natural: element.naturalWidth,
      }));
      const scale = workspace.getByRole('combobox', { name: 'Масштаб схемы' });
      await expect(scale).toHaveValue('readable');
      expect(dimensions.rendered).toBeGreaterThanOrEqual(dimensions.natural);
      await scale.selectOption('width');
      await expect(scale).toHaveValue('width');
      await expect
        .poll(() =>
          canvas.evaluate((element) => {
            const image = element.querySelector('img');
            const style = getComputedStyle(element);
            const padding = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
            return Math.abs(
              (image?.getBoundingClientRect().width ?? 0) + padding - element.clientWidth,
            );
          }),
        )
        .toBeLessThanOrEqual(1);
      await scale.selectOption('fit');
      expect(
        await canvas.evaluate((element) => element.scrollWidth - element.clientWidth),
      ).toBeLessThanOrEqual(1);
      await expect(scale).toHaveValue('fit');
      await scale.selectOption('readable');
      const tiles = workspace.locator('.model-view-tile');
      const first = await tiles.nth(0).boundingBox();
      const second = await tiles.nth(1).boundingBox();
      if (!first || !second) throw new Error('Two view tiles missing');
      if (width < 650) expect(second.y).toBeGreaterThanOrEqual(first.y + first.height);
      else expect(second.y).toBe(first.y);
      expect(
        (await new AxeBuilder({ page }).include('.model-workspace').analyze()).violations,
      ).toEqual([]);
    }
  }
}

async function checkDialogKeyboard(page: Page, title: string) {
  const expand = page.getByRole('button', { name: 'Развернуть схему' });
  await expand.focus();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog', { name: `Увеличенная схема: ${title}` });
  await expect(dialog).toBeVisible();
  await checkDiagramHelpReturn(page, dialog);
  const close = dialog.getByRole('button', { name: 'Закрыть схему' });
  await close.focus();
  await page.keyboard.press('Shift+Tab');
  await expect(dialog.getByRole('region', { name: 'Прокрутка увеличенной схемы' })).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(close).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(expand).toBeFocused();
}
