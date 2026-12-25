import { expect, test, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { copyFileSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { z } from 'zod';
import { architectureState } from './design-helpers';
import { zCheckJournal } from '../src/shared/api/generated/zod.gen';

const task = process.env['P09_TASK'];
const output = process.env['P09_EVIDENCE'];
test.skip(!task, 'Requires saved case A with the P08 journal on a disposable runtime.');
test.use({ viewport: { width: 1920, height: 1080 }, colorScheme: 'light', locale: 'ru-RU' });

async function capture(page: Page, name: string) {
  if (output)
    await page.screenshot({ path: resolve(output, name + '.png'), animations: 'disabled' });
}

async function download(page: Page, label: string, path: string) {
  const [file] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: label, exact: true }).press('Enter'),
  ]);
  await file.saveAs(path);
}

async function layouts(page: Page) {
  for (const [width, height] of [
    [1440, 900],
    [390, 844],
  ] as const) {
    await page.setViewportSize({ width, height });
    for (const colorScheme of ['dark', 'light'] as const) {
      await page.emulateMedia({ colorScheme });
      await page.locator('#overview-artifacts').evaluate((e) => e.scrollIntoView());
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      await capture(page, `artifacts-${width}-${colorScheme}`);
    }
  }
  await page.setViewportSize({ width: 1920, height: 1080 });
}

function unpack(archive: string, directory: string) {
  const names = execFileSync('unzip', ['-Z1', archive], { encoding: 'utf8' }).trim().split('\n');
  expect(names.sort()).toEqual([
    'A-01.html',
    'A-02.html',
    'A-03.puml',
    'A-03.svg',
    'A-04.html',
    'A-05.puml',
    'A-05.svg',
    'A-06.json',
    'A-07.html',
    'index.html',
    'manifest.json',
  ]);
  execFileSync('unzip', ['-q', archive, '-d', directory]);
  const manifest = z
    .object({
      files: z.array(z.object({ path: z.string(), sha256: z.string() })),
      draft: z.object({ version: z.number(), digest: z.string() }),
      status: z.string(),
    })
    .parse(JSON.parse(readFileSync(resolve(directory, 'manifest.json'), 'utf8')));
  expect(manifest.status).toBe('Черновик. Не согласовано');
  expect(manifest.files.map((f) => f.path).sort()).toEqual(names.slice(0, -1));
  for (const file of manifest.files) {
    expect(
      createHash('sha256')
        .update(readFileSync(resolve(directory, file.path)))
        .digest('hex'),
    ).toBe(file.sha256);
  }
  for (const artifact of ['A-03', 'A-05']) {
    expect(readFileSync(resolve(directory, artifact + '.svg'), 'utf8')).not.toMatch(/>[NE][0-9]+:/);
    expect(readFileSync(resolve(directory, artifact + '.puml'), 'utf8')).not.toMatch(
      /(?:"|: )[NE][0-9]+:/,
    );
  }
  return manifest;
}

async function checkLinks(page: Page, dir: string, files: string[]) {
  const targets = new Map<string, string[]>();
  const refs: URL[] = [];
  for (const file of files.filter((f) => f.endsWith('.html'))) {
    await page.goto(pathToFileURL(resolve(dir, file)).href);
    const info = await page.evaluate(() => ({
      ids: Array.from(document.querySelectorAll('[id]'), (e) => e.id),
      links: Array.from(document.links, (e) => e.href),
      images: Array.from(document.images, (e) => e.naturalWidth),
    }));
    targets.set(file, info.ids);
    refs.push(...info.links.map((h) => new URL(h)));
    expect(info.images.every((w) => w > 0)).toBeTruthy();
  }
  const broken = refs.filter((url) => {
    const file = url.pathname.split('/').at(-1)!;
    return (
      url.protocol !== 'file:' ||
      !files.includes(file) ||
      (url.hash && !targets.get(file)?.includes(url.hash.slice(1)))
    );
  });
  expect(broken).toEqual([]);
}

async function offline(page: Page, dir: string, files: string[]) {
  const external: string[] = [];
  page.on('request', (request) => {
    if (!request.url().startsWith('file:')) external.push(request.url());
  });
  await page.context().setOffline(true);
  await checkLinks(page, dir, files);
  await expect(page.getByRole('heading', { name: 'Архитектурный черновик' })).toBeVisible();
  await expect(page.getByRole('img')).toHaveCount(2);
  await capture(page, 'index');
  await page.getByRole('link', { name: 'A-01' }).click();
  const row = page
    .getByRole('row')
    .filter({ has: page.locator('strong').filter({ hasText: /^R-02\b/ }) });
  const relations = row.getByText(/^Показать связи \(\d+\)$/);
  await relations.press('Enter');
  await row.getByRole('link', { name: 'Передача справочника' }).click();
  await expect(page.locator(':target')).toContainText('06:15 UTC');
  await capture(page, 'data');
  await page.getByRole('link', { name: 'Открыть схему потоков →' }).click();
  await expect(page.locator(':target')).toContainText('Передача справочника');
  await capture(page, 'flows');
  await page.getByRole('link', { name: 'Смотреть ↓' }).last().click();
  await expect(page.locator(':target')).toContainText('Запрос справочника');
  await capture(page, 'calls');
  await page.getByRole('link', { name: 'A-01' }).click();
  await relations.press('Enter');
  const decision = row.getByRole('link', { name: /^Решение №\d+$/ });
  const title = await decision.innerText();
  const requirementId = await row.getAttribute('id');
  expect(requirementId).toBeTruthy();
  await decision.click();
  await expect(page.locator(':target')).toContainText(title);
  await expect(
    page.locator(':target').getByRole('link', { name: 'R-02', exact: true }),
  ).toHaveAttribute('href', `A-01.html#${requirementId}`);
  await expect(page.locator(':target')).toContainText('Альтернатива');
  await page.locator(':target').getByRole('link', { name: 'Открытые риски ↑' }).click();
  await expect(page.locator(':target')).toContainText('N-01');
  await expect(page.getByText('Срок соблюдён', { exact: true })).toBeVisible();
  await expect(page.getByText('Частично подтверждено вручную')).toBeVisible();
  await expect(page.getByText(/Устарело · №2/)).toBeVisible();
  await capture(page, 'report');
  expect(external).toEqual([]);
}

test('A · комплект после проверки и чтение без сети', async ({ page, browser }, info) => {
  test.setTimeout(120000);
  const path = '/tasks/' + task;
  const root = '/api' + path;
  const state = await architectureState(page, root);
  const journal = async () =>
    zCheckJournal.parse(await (await page.request.get(root + '/architecture-checks/runs')).json());
  const before = await journal();
  expect(before.history[0]?.outcome).toBe('passed');
  await page.goto(path);
  const zip = page.getByRole('button', { name: 'Скачать ZIP' });
  await expect(page.getByRole('heading', { level: 1, name: 'Обзор проектирования' })).toBeVisible();
  await expect(zip).toHaveCount(0);
  await capture(page, 'overview');
  await page.getByRole('link', { name: 'Посмотреть артефакты' }).press('Enter');
  await expect(page.getByRole('heading', { level: 1, name: 'Итоговые артефакты' })).toBeVisible();
  await expect(zip).toBeEnabled({ timeout: 15000 });
  const section = page.locator('#overview-artifacts');
  await expect(section).toBeFocused();
  await expect(section).toContainText('N-01');
  await section.evaluate((element) => element.scrollIntoView({ behavior: 'instant' }));
  await expect(section.getByRole('button', { name: 'Скачать A-07 · HTML' })).toBeInViewport({
    ratio: 1,
  });
  await capture(page, 'artifacts');
  await page.getByRole('button', { name: /Открыть A-03/ }).click();
  const preview = page.getByRole('dialog');
  const image = preview.getByRole('img');
  await expect(image).toBeVisible();
  await expect
    .poll(() => image.evaluate((el: HTMLImageElement) => el.naturalWidth))
    .toBeGreaterThan(0);
  await expect(preview.getByRole('link', { name: 'Открыть в модели' })).toHaveAttribute(
    'href',
    /view=[a-f0-9-]{36}&section=data/,
  );
  await preview.getByRole('button', { name: 'Показать PlantUML' }).click();
  await expect(preview.locator('pre')).toContainText('@startuml');
  await page.keyboard.press('Escape');
  await expect(preview).toHaveCount(0);
  const archive = info.outputPath('draft.zip');
  const dir = info.outputPath('offline');
  await download(page, 'Скачать ZIP', archive);
  const manifest = unpack(archive, dir);
  expect(manifest.draft).toEqual({ version: state.version, digest: state.digest });
  if (output) copyFileSync(archive, resolve(output, 'example-A.zip'));
  const single = info.outputPath('A-07.html');
  await download(page, 'Скачать A-07 · HTML', single);
  expect(readFileSync(single).equals(readFileSync(resolve(dir, 'A-07.html')))).toBeTruthy();
  for (const [label, file] of [
    ['A-03 · SVG', 'A-03.svg'],
    ['A-05 · PlantUML', 'A-05.puml'],
  ] as const) {
    const saved = info.outputPath(file);
    await download(page, 'Скачать ' + label, saved);
    expect(readFileSync(saved).equals(readFileSync(resolve(dir, file)))).toBeTruthy();
  }
  const select = page.getByLabel('Редакция комплекта');
  await select.selectOption('2');
  await page.reload();
  await expect(select).toHaveValue('2');
  await expect(zip).toBeEnabled({ timeout: 10000 });
  const history = info.outputPath('previous.html');
  await download(page, 'Скачать A-07 · HTML', history);
  expect(readFileSync(history, 'utf8')).not.toContain('Срок соблюдён');
  await expect(section).toContainText('Можно открыть 7 из 7 артефактов');
  await expect(section).toContainText('Согласование вне приложения');
  await expect(section).not.toContainText('из 7 согласовано');
  await layouts(page);
  await select.selectOption('1');
  await expect(zip).toBeDisabled({ timeout: 10000 });
  await capture(page, 'unavailable');
  expect(await architectureState(page, root)).toEqual(state);
  expect(await journal()).toEqual(before);
  const reader = await browser.newPage({
    viewport: { width: 1920, height: 1080 },
    javaScriptEnabled: false,
  });
  await reader.context().setOffline(true);
  await reader.goto(pathToFileURL(history).href);
  await expect(reader.getByText('Нарушение срока')).toBeVisible();
  await offline(reader, dir, [...manifest.files.map((f) => f.path), 'manifest.json']);
  await reader.close();
});
