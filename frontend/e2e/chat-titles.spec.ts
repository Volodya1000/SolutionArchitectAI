import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { z } from 'zod';
import {
  createChat,
  fetchChatState,
  send,
  waitForCompletedResponse,
  openDiscussions,
} from './chat-helpers';

const fakeUrl = process.env['SAA_TEST_LLM_URL'];
const callsSchema = z.array(
  z.object({ messages: z.array(z.object({ role: z.string(), content: z.string() })) }),
);

test.beforeEach(() => {
  test.skip(
    !fakeUrl || new URL(fakeUrl).hostname !== '127.0.0.1',
    'Requires the isolated fake provider',
  );
});

async function titleCalls(request: APIRequestContext, token: string) {
  const response = await request.get(`${fakeUrl}/test/title/requests`);
  expect(response.ok()).toBe(true);
  const payload: unknown = await response.json();
  return callsSchema
    .parse(payload)
    .filter((call) => call.messages.some((message) => message.content.includes(token)));
}

function currentChat(page: Page, chat: string) {
  return page
    .getByRole('navigation', { name: 'Чаты' })
    .locator('.chat-item')
    .filter({ has: page.locator(`a[href="${new URL(chat).pathname}"]`) });
}

async function blockedTitle(page: Page) {
  const token = crypto.randomUUID();
  const chat = await createChat(page);
  await send(
    page,
    `Нужна помощь\nОбсудим ответственность платёжного сервиса. [title:hold:${token}]`,
  );
  await waitForCompletedResponse(page);
  await expect.poll(async () => (await titleCalls(page.request, token)).length).toBe(1);
  await expect(page.getByRole('heading', { name: 'Новый чат', exact: true })).toBeVisible();
  return { token, chat };
}

test('a semantic model title arrives after the answer in the header and discussion list without reload', async ({
  page,
}, testInfo) => {
  await page.goto('/');
  const { token, chat } = await blockedTitle(page);
  await page.request.post(`${fakeUrl}/test/title/release/${token}`);
  const title = 'Границы платёжного сервиса';
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
  expect((await fetchChatState(page, chat)).chat.title_state).toBe('completed');
  await page.screenshot({ path: testInfo.outputPath('llm-title-after-answer.png') });
  await page.reload();
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
  expect(await titleCalls(page.request, token)).toHaveLength(1);
  await openDiscussions(page);
  await expect(currentChat(page, chat).getByRole('link')).toHaveText(title);
});

for (const manual of ['План интеграции', 'Новый чат']) {
  test(`manual name ${manual} wins while the model title is blocked`, async ({
    page,
  }, testInfo) => {
    await page.goto('/');
    const { token, chat } = await blockedTitle(page);
    await openDiscussions(page);
    await currentChat(page, chat)
      .getByLabel(/^Действия чата:/)
      .click();
    await currentChat(page, chat).getByRole('textbox', { name: 'Название чата' }).fill(manual);
    await currentChat(page, chat)
      .getByRole('button', { name: 'Сохранить название', exact: true })
      .click();
    await expect(currentChat(page, chat).getByRole('link')).toHaveText(manual);
    await page.goto(chat);
    await expect(page.getByRole('heading', { name: manual, exact: true })).toBeVisible();
    await page.request.post(`${fakeUrl}/test/title/release/${token}`);
    // The next answer uses the same model capacity; its completion proves the blocked title task finished.
    await send(page, 'Продолжим обсуждение интеграции');
    await waitForCompletedResponse(page);
    expect((await fetchChatState(page, chat)).chat).toMatchObject({
      title: manual,
      title_state: 'manual',
    });
    await expect(page.getByRole('heading', { name: manual, exact: true })).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath('manual-title-wins.png') });
    await page.reload();
    await expect(page.getByRole('heading', { name: manual, exact: true })).toBeVisible();
    expect(await titleCalls(page.request, token)).toHaveLength(1);
  });
}

test('a title completed on Documents appears on return to the chat without reload', async ({
  page,
}, testInfo) => {
  await page.goto('/');
  const { token, chat } = await blockedTitle(page);
  await page.getByRole('link', { name: 'Документы', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Документы', exact: true, level: 1 }),
  ).toBeVisible();
  await page.request.post(`${fakeUrl}/test/title/release/${token}`);
  await expect
    .poll(async () => (await fetchChatState(page, chat)).chat.title_state)
    .toBe('completed');
  // Deliver the completed history before any new SSE event; an old cached stream must not mask the stale list.
  await page.route('**/api/runs/*/events', (route) =>
    route.fulfill({ status: 200, contentType: 'text/event-stream', body: '' }),
  );
  await openDiscussions(page);
  await currentChat(page, chat).getByRole('link').click();
  await expect(page).toHaveURL(chat);
  await expect(
    page.getByRole('heading', { name: 'Границы платёжного сервиса', exact: true }),
  ).toBeVisible();
  await openDiscussions(page);
  await expect(currentChat(page, chat).getByRole('link')).toHaveText('Границы платёжного сервиса');
  expect(await titleCalls(page.request, token)).toHaveLength(1);
  await page.screenshot({ path: testInfo.outputPath('llm-title-after-navigation.png') });
});
