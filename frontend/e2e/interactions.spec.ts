import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { z } from 'zod';
import {
  zDiagramChoice,
  zDiscussionView,
  zModelData,
  zModelInteractions,
  zModelView,
} from '../src/shared/api/generated/zod.gen';

const taskId = process.env['STAGE12_TASK_ID'] ?? '10000000-0000-4000-8000-000000000002';
const root = `/tasks/${taskId}`;
const api = `/api${root}`;
const output = resolve(process.env['STAGE12_SCREENSHOT_DIR'] ?? '../.build/stage12-ui');
const executablePath = process.env['PLAYWRIGHT_EXECUTABLE_PATH'];
test.use(executablePath ? { launchOptions: { executablePath } } : {});

test('persisted reference keeps A04 calls separate from response flows across A05 and pinned discussions', async ({
  page,
}) => {
  test.skip(
    process.env['STAGE12_DISPOSABLE_RUNTIME'] !== '1',
    'Requires an isolated persisted reporting reference and real PostgreSQL/Git/PlantUML; this test does not evaluate model generation.',
  );
  test.setTimeout(180000);
  const choices = z
    .array(zDiagramChoice)
    .parse(await (await page.request.get(api + '/diagram-sources')).json());
  const choice = choices.find(
    (item) =>
      item.source.kind === 'draft' &&
      item.source.version === Number(process.env['STAGE12_DRAFT_VERSION'] ?? 1),
  );
  if (!choice) throw new Error('Pinned reference revision is missing');
  const interactions = zModelInteractions.parse(
    await (await page.request.post(api + '/model-interactions', { data: choice.source })).json(),
  );
  const data = zModelData.parse(
    await (await page.request.post(api + '/model-data', { data: choice.source })).json(),
  );
  const call = interactions.interactions.find(
    (item) =>
      item.initiator.name === 'Сервис загрузки данных' &&
      item.receiver.name === 'Система учёта подразделений' &&
      item.interface !== null &&
      item.protocol === 'HTTPS' &&
      item.port === '443',
  );
  if (!call)
    throw new Error('Reference oracle: loader must initiate the directory call over HTTPS/443');
  const flow = call.flows.find(
    (item) =>
      item.source.name === 'Система учёта подразделений' &&
      item.target.name === 'Сервис загрузки данных' &&
      item.data_sets.some((entry) => entry.name === 'Справочник подразделений'),
  );
  if (!flow)
    throw new Error('Reference oracle: directory must return from department system to loader');
  expect(data.flows.find((item) => item.id === flow.id)?.interaction_id).toBe(call.id);
  const usage = call.usages[0];
  if (!usage || !flow.usages[0])
    throw new Error('Reference call and flow require actual view occurrences');
  const view = zModelView.parse(
    await (
      await page.request.post(api + '/model-view', {
        data: { source: choice.source, view_id: usage.view_id },
      })
    ).json(),
  );
  verifyCallLabel(view, call);
  const query = new URLSearchParams({
    snapshot: JSON.stringify(choice.source),
    view: usage.view_id,
    section: 'interactions',
    tab: 'matrix',
  });
  const before = (await (await page.request.get(api + '/architecture-draft')).json()) as unknown;
  await mkdir(output, { recursive: true });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const theme of ['light', 'dark']) {
      await page.goto(`${root}/model?${query.toString()}`);
      await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(theme);
      const matrix = page.getByRole('region', { name: 'Матрица вызовов', exact: true });
      await expect(
        matrix.getByRole('row').filter({ has: page.getByRole('button', { name: /^На схеме:/ }) }),
      ).toHaveCount(interactions.interactions.length);
      const row = matrix
        .getByRole('row')
        .filter({ has: page.getByRole('button', { name: call.name, exact: true }) });
      await expect(row).toContainText('HTTPS');
      await expect(row).toContainText('443');
      await expect(row).toContainText('Система учёта подразделений → Сервис загрузки данных');
      await row.scrollIntoViewIfNeeded();
      await verifyLayout(page, width);
      await capture(page, `reference-call-matrix-${width}-${theme}`);

      await page.getByRole('button', { name: 'Каталог объектов', exact: true }).click();
      await expect(
        page.getByRole('region', { name: 'Каталог систем и интерфейсов' }),
      ).toContainText(call.interface!.name);
      await verifyLayout(page, width);
      await capture(page, `reference-system-catalog-${width}-${theme}`);
      await page.getByRole('button', { name: 'Матрица связей', exact: true }).click();
      const show = page.getByRole('button', { name: `На схеме: ${call.name}`, exact: true });
      await show.focus();
      await page.keyboard.press('Enter');
      const selected = page.getByRole('region', { name: 'Выбранный вызов', exact: true });
      await expect(selected).toBeFocused();
      await expect(selected).toContainText('Сервис загрузки данных → Система учёта подразделений');
      await expect(selected).toContainText('стрелка вызова выделена');
      const image = page.getByRole('img', { name: usage.view_name, exact: true });
      const arrows = await image.evaluate((element: HTMLImageElement) => {
        const svg = new DOMParser().parseFromString(
          decodeURIComponent(element.src.split(',')[1]!),
          'image/svg+xml',
        );
        return [...svg.querySelectorAll('[data-selected-flow]')].map((group) =>
          group.getAttribute('data-selected-flow'),
        );
      });
      expect(arrows).toEqual([call.id]);
      expect(JSON.parse(new URL(page.url()).searchParams.get('snapshot')!) as unknown).toEqual(
        choice.source,
      );
      await expect(page.getByRole('link', { name: 'Скачать SVG', exact: true })).toHaveAttribute(
        'href',
        `data:image/svg+xml;charset=utf-8,${encodeURIComponent(view.svg)}`,
      );
      await selected.scrollIntoViewIfNeeded();
      await verifyLayout(page, width);
      await capture(page, `reference-call-arrow-${width}-${theme}`);
      await verifyExpandedDiagram(page, usage.view_name, width, theme);
      expect(
        (await new AxeBuilder({ page }).include('.model-workspace').analyze()).violations,
      ).toEqual([]);
      await selected
        .getByText(`Связанные потоки данных (${call.flows.length})`, { exact: true })
        .click();
      await selected.getByRole('button', { name: flow.name, exact: true }).click();
      const response = page.getByRole('region', { name: 'Выбранный поток', exact: true });
      await expect(response).toContainText('Система учёта подразделений → Сервис загрузки данных');
      expect(new URL(page.url()).searchParams.get('edge')).toBe(flow.id);
      await response.getByRole('button', { name: 'Свойства и основание' }).click();
      const dialog = page.getByRole('dialog');
      await expect(dialog.getByRole('link', { name: /^Открыть источник/ }).first()).toBeVisible();
      await dialog.getByRole('button', { name: /Открыть связанный вызов/ }).click();
      await expect(dialog).toContainText(call.name);
      await expect(dialog).toContainText('HTTPS');
      await verifyLayout(page, width);
      await capture(page, `reference-call-properties-${width}-${theme}`);
    }
  }
  await page.getByRole('dialog').getByRole('button', { name: 'Закрыть свойства' }).click();
  await verifyExport(page, choice.source, call.name);
  await page.goto(
    `${root}/model?${new URLSearchParams({ snapshot: JSON.stringify(choice.source), view: usage.view_id, section: 'interactions', tab: 'matrix', interaction: call.id }).toString()}`,
  );
  await page.getByRole('dialog').getByRole('button', { name: 'Обсудить', exact: true }).click();
  const composer = page.getByRole('textbox', { name: 'Сообщение', exact: true });
  await expect(composer).toBeInViewport();
  await page.getByRole('button', { name: 'Контекст и действия', exact: true }).press('Enter');
  await expect(composer).toBeHidden();
  await expect(page.getByText('Обсуждение взаимодействий', { exact: true })).toBeVisible();
  const chatId = new URL(page.url()).pathname.split('/').at(-1)!;
  const discussion = zDiscussionView.parse(
    await (await page.request.get(`${api}/chats/${chatId}/discussion`)).json(),
  );
  expect(discussion.model_design_scope).toBe('interactions');
  expect(discussion.model_source).toEqual(choice.source);
  expect(discussion.model_subject_id).toBe(call.id);
  await capture(page, 'reference-pinned-call-discussion-390-dark');
  await page.getByRole('link', { name: 'Вернуться к взаимодействиям выбранной редакции' }).click();
  await expect(page.getByRole('dialog')).toContainText(call.name);
  expect(JSON.parse(new URL(page.url()).searchParams.get('snapshot')!) as unknown).toEqual(
    choice.source,
  );
  await page.reload();
  await expect(page.getByRole('dialog')).toContainText(call.name);
  expect((await (await page.request.get(api + '/architecture-draft')).json()) as unknown).toEqual(
    before,
  );
  await writeFile(
    resolve(output, 'reference-manifest.json'),
    JSON.stringify(
      {
        scenario: 'persisted_manual_reporting_reference',
        semantic_model_evaluation: false,
        source: choice.source,
        task_id: taskId,
        interaction_id: call.id,
        response_flow_id: flow.id,
        interaction_count: interactions.interactions.length,
        flow_count: data.flows.length,
        captures:
          '1440×900 and 390×900; light and dark; A04 catalog and matrix, A05 selected call, properties, pinned discussion',
      },
      null,
      2,
    ),
  );
});

async function verifyLayout(page: Page, width: number) {
  const dimensions = await page.evaluate(() => ({
    width: document.documentElement.scrollWidth,
    height: document.documentElement.scrollHeight,
    viewport: window.innerHeight,
  }));
  expect(dimensions.width).toBeLessThanOrEqual(width);
  expect(dimensions.height).toBeLessThanOrEqual(dimensions.viewport);
  const visible = await page.locator('.model-workspace').evaluate((element) => {
    const clone = element.cloneNode(true) as HTMLElement;
    clone.querySelectorAll('details:not([open])').forEach((entry) => entry.remove());
    return clone.textContent;
  });
  expect(visible).not.toMatch(/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9-]{23}/i);
  expect(visible).not.toMatch(/[a-f0-9]{40,64}/i);
}

async function capture(page: Page, name: string) {
  await page.screenshot({ path: resolve(output, `${name}.png`), animations: 'disabled' });
}

async function verifyExpandedDiagram(page: Page, name: string, width: number, theme: string) {
  await page.getByRole('button', { name: 'Развернуть схему', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: `Увеличенная схема: ${name}`, exact: true });
  await expect(dialog).toBeVisible();
  if (width === 390)
    await dialog.getByRole('button', { name: 'Уменьшить масштаб', exact: true }).click();
  await verifyLayout(page, width);
  await capture(page, `reference-call-expanded-${width}-${theme}`);
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();
}

async function verifyExport(
  page: Page,
  source: z.infer<typeof zDiagramChoice>['source'],
  name: string,
) {
  const result = page.waitForResponse((response) =>
    response.url().endsWith('/model-interactions/export'),
  );
  const file = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Скачать таблицу HTML', exact: true }).click();
  const response = await result;
  expect(response.status()).toBe(200);
  expect(response.request().postDataJSON() as unknown).toEqual(source);
  const download = await file;
  expect(download.suggestedFilename()).toBe('A-04.html');
  const filename = resolve(output, 'reference-A-04.html');
  await download.saveAs(filename);
  const html = await readFile(filename, 'utf-8');
  expect(html).toContain(name);
  const visibleText = await page.evaluate((markup) => {
    const document = new DOMParser().parseFromString(markup, 'text/html');
    document.querySelectorAll('details').forEach((entry) => entry.remove());
    return document.body.textContent;
  }, html);
  expect(visibleText).not.toMatch(/\b[a-f0-9]{12,64}\b/i);
}

function verifyCallLabel(
  view: z.infer<typeof zModelView>,
  call: z.infer<typeof zModelInteractions>['interactions'][number],
) {
  const renderedCall = view.projection.edges.find((edge) => edge.entity_id === call.id);
  expect(renderedCall?.label).toContain(call.interface!.name);
  expect(renderedCall?.label).toContain('HTTPS/443');
}
