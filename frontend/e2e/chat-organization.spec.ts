import { expect, test } from '@playwright/test';
import {
  createChat,
  send,
  waitForCompletedResponse,
  fetchChatState,
  openDiscussions,
} from './chat-helpers';

test('manual rename during an answer, durable pin and unpin', async ({ page }, testInfo) => {
  test.setTimeout(90000);
  await page.goto('/');
  const first = await createChat(page);
  const fakeUrl = process.env['SAA_TEST_LLM_URL'];
  const token = crypto.randomUUID();
  const marker = fakeUrl ? `[answer:hold:${token}]` : '[slow]';
  await send(page, `# **Платежи** ${marker}`);
  await expect
    .poll(async () => (await fetchChatState(page, first)).runs[0]?.content, { timeout: 15000 })
    .toBeTruthy();
  try {
    await openDiscussions(page);
    await expect(page.getByRole('link', { name: 'Новый чат', exact: true })).toBeVisible();
    await page.getByLabel('Действия чата: Новый чат', { exact: true }).click();
    await page.getByRole('textbox', { name: 'Название чата' }).fill('План платежей');
    await page.getByRole('button', { name: 'Сохранить название' }).click();
    await expect(page.getByRole('link', { name: /^План платежей/ })).toBeVisible();
    await page.getByRole('button', { name: 'Закрепить чат', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Открепить чат', exact: true })).toBeVisible();
    expect((await fetchChatState(page, first)).runs[0]?.status).toBe('running');
  } finally {
    if (fakeUrl) {
      expect(new URL(fakeUrl).hostname).toBe('127.0.0.1');
      const release = await page.request.post(`${fakeUrl}/test/answer/release/${token}`);
      expect(release.ok()).toBe(true);
    }
  }
  await expect
    .poll(async () => (await fetchChatState(page, first)).runs[0]?.status, { timeout: 60000 })
    .toBe('completed');
  await page.reload();
  await expect(page.getByRole('link', { name: /^План платежей/ })).toBeVisible();
  const second = await createChat(page);
  await expect(page.getByRole('region', { name: 'История сообщений' })).not.toContainText(marker);
  await openDiscussions(page);
  const chats = page.getByRole('navigation', { name: 'Чаты' });
  await expect(chats.getByRole('link').first()).toHaveAttribute('href', new URL(first).pathname);
  await expect(chats.getByRole('link', { name: /План платежей/ })).toHaveText(
    'План платежей (закреплён)',
  );
  await page.getByLabel('Действия чата: План платежей', { exact: true }).click();
  await page.screenshot({ path: testInfo.outputPath('chat-name-and-pin.png') });
  await page.getByRole('button', { name: 'Открепить чат', exact: true }).click();
  await page.reload();
  await expect(chats.getByRole('link').first()).toHaveAttribute('href', new URL(second).pathname);
  await page.getByLabel('Действия чата: План платежей', { exact: true }).click();
  await expect(page.getByRole('button', { name: 'Закрепить чат', exact: true })).toBeVisible();
});

for (const viewport of [
  { width: 1280, height: 900 },
  { width: 390, height: 844 },
]) {
  test(`portrait, wide and unavailable images fit the message at ${viewport.width}px`, async ({
    page,
    context,
  }, testInfo) => {
    await page.setViewportSize(viewport);
    await context.route('**/synthetic-image-*.svg', async (route) => {
      const portrait = route.request().url().includes('portrait');
      if (route.request().url().includes('broken')) {
        await route.fulfill({ status: 404, body: 'Synthetic missing image' });
        return;
      }
      const width = portrait ? 300 : 1800;
      const height = portrait ? 900 : 300;
      await route.fulfill({
        contentType: 'image/svg+xml',
        body: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"><rect width="100%" height="100%" fill="#dbeafe"/><circle cx="${width / 2}" cy="${height / 2}" r="100" fill="#2563eb"/><text x="20" y="40" font-size="24">Synthetic ${portrait ? 'portrait' : 'wide'} image</text></svg>`,
      });
    });
    await page.goto('/');
    await createChat(page);
    await send(
      page,
      'Вложения\n\n![Портрет](/synthetic-image-portrait.svg)\n\n![Панорама](/synthetic-image-wide.svg)\n\n![Ошибка](/synthetic-image-broken.svg)',
    );
    await waitForCompletedResponse(page);
    const answer = page.getByRole('article', { name: 'Ответ ассистента' }).last();
    for (const [name, ratio] of [
      ['Портрет', 1 / 3],
      ['Панорама', 6],
    ] as const) {
      const image = answer.getByRole('img', { name, exact: true });
      await image.scrollIntoViewIfNeeded();
      await expect(image).toBeVisible();
      const size = await image.evaluate((element) => {
        const bounds = element.getBoundingClientRect();
        const message = element.closest('.message-body')!.getBoundingClientRect();
        return {
          width: bounds.width - 2,
          height: bounds.height - 2,
          inside: bounds.left >= message.left && bounds.right <= message.right + 1,
        };
      });
      expect(size.height).toBeLessThanOrEqual(420);
      expect(size.width / size.height).toBeCloseTo(ratio, 1);
      expect(size.inside).toBe(true);
    }
    await expect(
      answer.getByRole('status').filter({ hasText: 'Не удалось загрузить изображение: Ошибка.' }),
    ).toBeVisible();
    await answer.getByRole('img', { name: 'Портрет', exact: true }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`images-${viewport.width}.png`) });
    await answer
      .getByRole('link', { name: 'Открыть изображение: Ошибка (новая вкладка)', exact: true })
      .scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`images-details-${viewport.width}.png`) });
    const original = answer.getByRole('link', {
      name: 'Открыть изображение: Портрет (новая вкладка)',
      exact: true,
    });
    await original.focus();
    const opened = page.waitForEvent('popup');
    await page.keyboard.press('Enter');
    const popup = await opened;
    await expect(popup).toHaveURL(/synthetic-image-portrait.svg$/);
    await popup.close();
  });
}
