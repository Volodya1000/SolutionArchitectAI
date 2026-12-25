import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { z } from 'zod';
import {
  zDiagramChoice,
  zDiagramViews,
  zModelData,
  zModelView,
} from '../src/shared/api/generated/zod.gen';

const taskId = process.env['STAGE11_TASK_ID'] ?? '10000000-0000-4000-8000-000000000002';
const taskRoot = `/tasks/${taskId}`;
const apiRoot = `/api${taskRoot}`;
const captureDirectory = resolve(process.env['STAGE11_SCREENSHOT_DIR'] ?? '../.build/stage11-ui');
const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});

test('manual reference catalog and flow rows keep one snapshot and open the matching real arrow in both themes and layouts', async ({
  page,
}) => {
  test.skip(
    process.env['STAGE11_DISPOSABLE_RUNTIME'] !== '1',
    'Requires the isolated manually prepared reporting reference; does not evaluate LLM generation.',
  );
  test.setTimeout(120000);
  const choices = z
    .array(zDiagramChoice)
    .parse(await (await page.request.get(apiRoot + '/diagram-sources')).json());
  const choice = choices.find(
    (item) =>
      item.source.kind === 'draft' &&
      item.source.version === Number(process.env['STAGE11_DRAFT_VERSION'] ?? 1),
  );
  if (!choice) throw new Error('Pinned manual reference revision is missing');
  const data = zModelData.parse(
    await (await page.request.post(apiRoot + '/model-data', { data: choice.source })).json(),
  );
  const directory = data.flows.find(
    (flow) =>
      flow.source.name === 'Система учёта подразделений' &&
      flow.target.name === 'Сервис загрузки данных' &&
      flow.data_sets.some((item) => item.name === 'Справочник подразделений'),
  );
  if (!directory)
    throw new Error('Reference oracle: directory must flow from department system to loader');
  const usage = directory.usages[0];
  if (!usage) throw new Error('Directory flow is absent from A-03');
  const view = zModelView.parse(
    await (
      await page.request.post(apiRoot + '/model-view', {
        data: { source: data.source, view_id: usage.view_id },
      })
    ).json(),
  );
  const before = (await (
    await page.request.get(apiRoot + '/architecture-draft')
  ).json()) as unknown;
  const query = new URLSearchParams({
    snapshot: JSON.stringify(data.source),
    view: usage.view_id,
    tab: 'matrix',
  });
  await mkdir(captureDirectory, { recursive: true });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.goto(`${taskRoot}/model?${query.toString()}`);
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      const matrix = page.getByRole('region', { name: 'Матрица потоков данных', exact: true });
      await expect(
        matrix.getByRole('row').filter({ has: page.getByRole('button', { name: /^На схеме:/ }) }),
      ).toHaveCount(data.flows.length);
      await checkViewport(page, width);
      await checkMobileFlow(page, directory.periodicity!, width);
      await capture(page, `manual-reference-matrix-${width}-${theme}`);
      await page.getByRole('button', { name: 'Каталог объектов', exact: true }).click();
      const catalog = page.getByRole('region', { name: 'Каталог наборов данных', exact: true });
      await expect(catalog.getByRole('row').filter({ has: page.getByRole('button') })).toHaveCount(
        data.data_sets.length,
      );
      await checkViewport(page, width);
      await checkMobileData(page, data, width);
      await capture(page, `manual-reference-catalog-${width}-${theme}`);
      await page.getByRole('button', { name: 'Матрица связей', exact: true }).click();
      const row = page
        .getByRole('row')
        .filter({ has: page.getByRole('button', { name: 'Получение справочника', exact: true }) });
      await expect(row).toContainText('Система учёта подразделений');
      await expect(row).toContainText('Сервис загрузки данных');
      await row
        .getByRole('button', { name: 'На схеме: Получение справочника', exact: true })
        .click();
      const selected = page.getByRole('region', { name: 'Выбранный поток', exact: true });
      await expect(selected).toContainText('Соответствующая стрелка выделена');
      await expect(selected).toBeFocused();
      expect(new URL(page.url()).searchParams.get('edge')).toBe(directory.id);
      expect(JSON.parse(new URL(page.url()).searchParams.get('snapshot')!) as unknown).toEqual(
        data.source,
      );
      const image = page.getByRole('img', { name: usage.view_name, exact: true });
      await expect
        .poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth))
        .toBeGreaterThan(0);
      const selectedArrow = await image.evaluate(readSelectedArrows);
      const edge = view.projection.edges.find((item) => item.entity_id === directory.id);
      if (!edge) throw new Error('The selected directory flow must belong to this projection');
      expect(view.projection.puml).toContain(
        `' ${edge.marker} instance=${edge.instance_id} relationship=${directory.id} source=${directory.source.id} target=${directory.target.id}`,
      );
      expect(selectedArrow).toEqual([
        {
          id: directory.id,
          instance: `e_${edge.instance_id.replaceAll('-', '')}`,
          source: `n_${edge.source_node_id.replaceAll('-', '')}`,
          target: `n_${edge.target_node_id.replaceAll('-', '')}`,
          labels: edge.label.replace(/\s+/gu, ' '),
        },
      ]);
      await checkViewport(page, width);
      await expect(page.getByRole('link', { name: 'Скачать SVG', exact: true })).toHaveAttribute(
        'href',
        `data:image/svg+xml;charset=utf-8,${encodeURIComponent(view.svg)}`,
      );
      await page
        .getByRole('region', { name: usage.view_name, exact: true })
        .evaluate((element) => element.scrollIntoView({ block: 'start', behavior: 'instant' }));
      await capture(page, `manual-reference-arrow-${width}-${theme}`);
      expect(
        (await new AxeBuilder({ page }).include('.model-workspace').analyze()).violations,
      ).toEqual([]);
    }
  }
  await verifyInteractionView(page, data, usage.view_id);
  expect(await (await page.request.get(apiRoot + '/architecture-draft')).json()).toEqual(before);
  await writeFile(
    resolve(captureDirectory, 'manual-reference-manifest.json'),
    JSON.stringify(
      {
        scenario: 'manual_reporting_reference',
        llm_generation: false,
        task_id: taskId,
        source: data.source,
        data_sets: data.data_sets.length,
        flows: data.flows.length,
        directory_flow: directory,
        captures: '1440×900 and 390×900; light and dark; catalog, matrix, selected arrow',
      },
      null,
      2,
    ),
  );
});

async function checkViewport(page: Page, width: number) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
    width,
  );
  const visibleText = await page.locator('.model-workspace').innerText();
  expect(visibleText).not.toMatch(/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9-]{23}/i);
  expect(visibleText).not.toMatch(/[a-f0-9]{40,64}/i);
}

async function capture(page: Page, name: string) {
  await page.screenshot({ path: resolve(captureDirectory, `${name}.png`), animations: 'disabled' });
}

async function withinPhone(locator: Locator) {
  await locator.evaluate((element) =>
    element.scrollIntoView({ block: 'center', behavior: 'instant' }),
  );
  const box = await locator.boundingBox();
  expect(box).not.toBeNull();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(390);
  expect(box!.y).toBeGreaterThanOrEqual(60);
  expect(box!.y + box!.height).toBeLessThanOrEqual(900);
}

async function checkMobileData(page: Page, data: z.infer<typeof zModelData>, width: number) {
  if (width !== 390) return;
  const selected = data.data_sets.find(
    (item) =>
      item.classification &&
      (item.storage?.name ?? item.storage_description) &&
      item.retention_period,
  );
  if (!selected)
    throw new Error('Manual reference must include classification, storage and retention');
  const row = page
    .getByRole('row')
    .filter({ has: page.getByRole('button', { name: selected.name, exact: true }) });
  for (const text of [
    selected.classification!,
    selected.storage?.name ?? selected.storage_description!,
    selected.retention_period!,
  ])
    await withinPhone(row.getByText(text, { exact: true }));
  await row.evaluate((element) => element.scrollIntoView({ block: 'start', behavior: 'instant' }));
}

async function checkMobileFlow(page: Page, periodicity: string, width: number) {
  if (width !== 390) return;
  const row = page
    .getByRole('row')
    .filter({ has: page.getByRole('button', { name: 'Получение справочника', exact: true }) });
  await withinPhone(row.getByText('Система учёта подразделений', { exact: true }));
  await withinPhone(row.getByText('Сервис загрузки данных', { exact: true }));
  await withinPhone(row.getByText(periodicity, { exact: true }));
  await row.evaluate((element) => element.scrollIntoView({ block: 'start', behavior: 'instant' }));
}

async function verifyInteractionView(
  page: Page,
  data: z.infer<typeof zModelData>,
  dataViewId: string,
) {
  const views = zDiagramViews.parse(
    await (await page.request.post(apiRoot + '/diagram-views', { data: data.source })).json(),
  ).views;
  const calls = views.find((item) => item.id !== dataViewId);
  if (!calls)
    throw new Error('Manual reporting reference must include the existing interaction view');
  const view = zModelView.parse(
    await (
      await page.request.post(apiRoot + '/model-view', {
        data: { source: data.source, view_id: calls.id },
      })
    ).json(),
  );
  expect(view.projection.edges.filter((edge) => edge.kind === 'interaction')).toHaveLength(11);
  const query = new URLSearchParams({
    snapshot: JSON.stringify(data.source),
    view: calls.id,
    tab: 'matrix',
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${taskRoot}/model?${query.toString()}`);
  await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption('light');
  const matrix = page.getByRole('region', { name: 'Матрица вызовов', exact: true });
  await expect(matrix.getByRole('row')).toHaveCount(12);
  await expect(matrix.getByRole('button', { name: /^На схеме:/ })).toHaveCount(11);
  await expect(
    page.getByRole('region', { name: 'Матрица потоков данных', exact: true }),
  ).toHaveCount(0);
  await capture(page, 'manual-reference-interactions-preserved-1440-light');
}

function readSelectedArrows(element: HTMLImageElement) {
  const svg = new DOMParser().parseFromString(
    decodeURIComponent(element.src.split(',')[1]!),
    'image/svg+xml',
  );
  return [...svg.querySelectorAll('[data-selected-flow]')].map((group) => ({
    id: group.attributes.getNamedItem('data-selected-flow')?.value,
    instance: group.id,
    source: group.attributes.getNamedItem('data-entity-1')?.value,
    target: group.attributes.getNamedItem('data-entity-2')?.value,
    labels: [...group.querySelectorAll('text')]
      .map((text) => text.textContent)
      .join(' ')
      .replace(/\s+/gu, ' '),
  }));
}
