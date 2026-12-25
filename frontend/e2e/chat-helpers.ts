import { expect, type Page } from '@playwright/test';
import { snapshotSchema, type Snapshot } from '../src/shared/api/contracts/chat-contracts';

export const LABELS = {
  newChat: 'Новый чат',
  messageInput: 'Сообщение',
  sendButton: 'Отправить сообщение',
  stopButton: 'Остановить генерацию',
  retrySendButton: 'Повторить отправку',
  themeSelect: 'Тема',
  assistant: 'Ответ ассистента',
} as const;
export const STATUS_TEXT = {
  completed: 'Ответ завершён',
  generating: 'Формируется ответ…',
  cancelledPartial: 'Генерация отменена. Частичный ответ сохранён.',
  llmFailedRetryable: 'Ответ не завершён. Можно отправить новый запрос.',
  networkOrHistoryError: /Соединение прервано|История недоступна/,
} as const;
export const THEMES = ['light', 'dark', 'system'] as const;
export const input = (page: Page) => page.getByRole('textbox', { name: LABELS.messageInput });
export const answers = (page: Page) => page.getByRole('article', { name: LABELS.assistant });

export async function expectModelActions(page: Page, columns: 1 | 2 | 4) {
  const tools = page.getByRole('group', { name: 'Действия с моделью', exact: true });
  const actions = tools.getByRole('button');
  await expect(actions).toHaveText([
    'Выбрать схему',
    'Предложить изменение',
    'Эскиз потоков данных',
    'Эскиз взаимодействий',
  ]);
  await tools.scrollIntoViewIfNeeded();
  await expect(tools).toBeInViewport({ ratio: 0.99 });
  const boxes = await actions.evaluateAll((buttons) =>
    buttons.map((button) => {
      const { left, right, top, bottom } = button.getBoundingClientRect();
      return { left, right, top, bottom, fits: button.scrollWidth <= button.clientWidth + 1 };
    }),
  );
  for (const [index, box] of boxes.entries()) {
    expect(box.fits).toBe(true);
    if (index % columns) {
      expect(box.top).toBe(boxes[index - 1]!.top);
      expect(box.left).toBeGreaterThanOrEqual(boxes[index - 1]!.right);
    }
    if (index >= columns) {
      expect(box.left).toBe(boxes[index - columns]!.left);
      expect(box.top).toBeGreaterThanOrEqual(boxes[index - columns]!.bottom);
    }
  }
}

export async function openDiscussions(page: Page): Promise<void> {
  if (new URL(page.url()).pathname === '/chats') return;
  const back = page.getByRole('link', { name: 'Все обсуждения', exact: true });
  if (await back.isVisible()) {
    await back.click();
  } else {
    const menu = page.getByRole('button', { name: 'Меню', exact: true });
    if (await menu.isVisible()) await menu.click();
    await page.getByRole('link', { name: 'Обсуждения', exact: true }).click();
  }
  await expect(page).toHaveURL(/\/chats(?:\?[^#]*)?$/);
}

export async function createChat(page: Page): Promise<string> {
  await openDiscussions(page);
  const previous = page.url();
  await page.getByRole('button', { name: LABELS.newChat, exact: true }).click();
  await expect(page).not.toHaveURL(previous);
  await expect(input(page)).toBeVisible();
  return page.url();
}

export async function send(page: Page, text: string): Promise<void> {
  await input(page).fill(text);
  await page.getByRole('button', { name: LABELS.sendButton }).click();
}

export async function waitForCompletedResponse(page: Page): Promise<void> {
  await expect(answers(page).last().getByText(STATUS_TEXT.completed, { exact: true })).toBeVisible({
    timeout: 15000,
  });
  await expect(page.getByRole('button', { name: LABELS.stopButton })).toHaveCount(0);
}

export async function cancelActiveGeneration(page: Page): Promise<void> {
  const stop = page.getByRole('button', { name: LABELS.stopButton });
  await expect(stop).toBeVisible();
  await stop.click();
  await expect(answers(page).last().getByText(STATUS_TEXT.cancelledPartial)).toBeVisible();
}

export async function fetchChatState(page: Page, chatUrl: string): Promise<Snapshot> {
  const match = /^\/chats\/([^/]+)$/.exec(new URL(chatUrl).pathname);
  if (!match?.[1]) throw new Error(`Expected a chat URL: ${chatUrl}`);
  const response = await page.request.get(`/api/chats/${match[1]}`);
  expect(response.ok(), `Read chat history: HTTP ${response.status()}`).toBe(true);
  const payload: unknown = await response.json();
  return snapshotSchema.parse(payload);
}
