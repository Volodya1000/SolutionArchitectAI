import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { chatSchema, snapshotSchema } from '../src/shared/api/contracts/chat-contracts';
import { discussionSchema } from '../src/shared/api/resources/discussions';
import { parsedSchema, versionSchema } from '../src/shared/api/resources/documents';
import { defaultTaskId } from '../src/shared/api/scope/task-address';
import { send, waitForCompletedResponse } from './chat-helpers';

test('named topic starts from the list, survives reload and keeps its distinct name', async ({
  page,
}) => {
  await page.goto(`/tasks/${defaultTaskId}/chats`);
  await page.getByRole('button', { name: 'Задать название', exact: true }).click();
  const title = page.getByRole('textbox', { name: 'Название обсуждения', exact: true });
  await expect(title).toBeFocused();
  const name = `Обработка ошибок загрузки ${crypto.randomUUID().slice(0, 8)}`;
  await title.fill(name);
  await page.getByRole('button', { name: 'Начать обсуждение', exact: true }).click();
  await expect(page.getByRole('textbox', { name: 'Сообщение', exact: true })).toBeVisible();
  const address = page.url();
  await page.reload();
  await expect(page.getByRole('heading', { name, exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Все обсуждения', exact: true }).click();
  const topic = page.getByRole('link', { name, exact: true });
  await expect(topic).toHaveAttribute('href', new URL(address).pathname);
  await topic.click();
  await expect(page).toHaveURL(address);
});

for (const scenario of [
  { width: 1440, height: 900, theme: 'light' },
  { width: 1440, height: 900, theme: 'dark' },
  { width: 390, height: 844, theme: 'light' },
  { width: 360, height: 800, theme: 'dark' },
] as const) {
  test(`finish, reload, history and resume keep source and messages at ${scenario.width}px ${scenario.theme}`, async ({
    page,
    request,
  }) => {
    test.setTimeout(60000);
    await page.setViewportSize({ width: scenario.width, height: scenario.height });
    const api = `/api/tasks/${defaultTaskId}`;
    const uploaded = await request.post(
      `${api}/documents?operation_id=${crypto.randomUUID()}&filename=BRD.md`,
      {
        data: '# BRD\n\nR-02 Загружать справочник ежедневно до формирования итогового отчёта.\n',
        headers: { 'Content-Type': 'text/markdown' },
      },
    );
    expect(uploaded.status()).toBe(201);
    const version = versionSchema.parse(await uploaded.json());
    const parsed = parsedSchema.parse(
      await (await request.get(`${api}/document-versions/${version.version_id}/parsed`)).json(),
    );
    const fragment = parsed.fragments.at(-1)!;
    const created = await request.post(`${api}/discussions`, {
      data: {
        operation_id: crypto.randomUUID(),
        subject: {
          kind: 'source',
          version_id: version.version_id,
          fragment_id: fragment.fragment_id,
        },
      },
    });
    expect(created.status()).toBe(201);
    const chat = chatSchema.parse(await created.json());
    const title = `R-02@BRD v1 · Ежедневная загрузка справочника и проверка полноты исходных данных ${scenario.width} ${scenario.theme}`;
    expect(
      (await request.patch(`${api}/chats/${chat.id}`, { data: { title, pinned: true } })).status(),
    ).toBe(200);
    const address = `/tasks/${defaultTaskId}/chats/${chat.id}`;
    const read = async () =>
      snapshotSchema.parse(await (await request.get(`${api}/chats/${chat.id}`)).json());
    const subject = discussionSchema.parse(
      await (await request.get(`${api}/chats/${chat.id}/discussion`)).json(),
    );
    await page.goto(address);
    await page.getByRole('combobox', { name: 'Тема', exact: true }).selectOption(scenario.theme);
    const source = page.getByRole('link', { name: 'Вернуться к источнику · BRD v1', exact: true });
    const context = page.getByRole('button', { name: 'Контекст и действия', exact: true });
    if (scenario.width < 500) await context.click();
    await expect(source).toHaveAttribute(
      'href',
      new RegExp(`version=${version.version_id}.*fragment=${fragment.fragment_id}`),
    );
    if (scenario.width < 500) await page.getByRole('button', { name: 'Скрыть контекст' }).click();
    await send(page, 'Как обеспечить ежедневную загрузку R-02 и сохранить проверяемый источник?');
    await waitForCompletedResponse(page);
    const before = await read();
    const answer = page.getByRole('article', { name: 'Ответ ассистента' }).first();
    await expect(answer.getByText(before.runs[0]!.model, { exact: true })).toBeVisible();
    const user = page.getByText('Вы · Архитектор', { exact: true });
    const positions = await page.locator('.thread-viewport').evaluate((viewport) => {
      const userMessage = viewport.querySelector('.user-message')!.getBoundingClientRect();
      const assistantMessage = viewport
        .querySelector('.assistant-message')!
        .getBoundingClientRect();
      const bounds = viewport.getBoundingClientRect();
      return {
        userLeft: userMessage.left,
        assistantLeft: assistantMessage.left,
        userRight: userMessage.right,
        assistantRight: assistantMessage.right,
        left: bounds.left,
        right: bounds.right,
        height: bounds.height,
      };
    });
    await expect(user).toBeVisible();
    expect(positions.userLeft).toBeGreaterThan(positions.assistantLeft);
    expect(positions.userRight).toBeGreaterThan(positions.assistantRight);
    expect(positions.assistantLeft).toBeGreaterThanOrEqual(positions.left);
    expect(positions.userRight).toBeLessThanOrEqual(positions.right);
    expect(positions.height).toBeGreaterThan(100);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true,
    );
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    const finish = page.getByRole('button', { name: 'Завершить тему', exact: true });
    await finish.focus();
    await page.keyboard.press('Enter');
    await expect(page.getByText('Тема завершена', { exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByRole('button', { name: 'Возобновить тему', exact: true })).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Сообщение', exact: true })).toHaveCount(0);
    await page.getByRole('link', { name: 'История обсуждений', exact: true }).click();
    await expect(page.getByRole('button', { name: /^Завершённые/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    const saved = page.getByRole('link', { name: `Источник ${title} (закреплён)`, exact: true });
    await saved.focus();
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(new RegExp(`${address}$`));
    if (scenario.width < 500) await context.click();
    await expect(source).toBeVisible();
    await source.click();
    await expect(page).toHaveURL(
      new RegExp(`version=${version.version_id}.*fragment=${fragment.fragment_id}`),
    );
    await page.goto(address);
    await page.getByRole('button', { name: 'Возобновить тему', exact: true }).click();
    await expect(page.getByRole('textbox', { name: 'Сообщение', exact: true })).toBeVisible();
    const reopened = await read();
    expect(reopened.chat.state).toBe('open');
    expect(reopened.chat.state_revision).toBe(2);
    expect(reopened.messages).toEqual(before.messages);
    expect(reopened.runs).toEqual(before.runs);
    expect(
      discussionSchema.parse(
        await (await request.get(`${api}/chats/${chat.id}/discussion`)).json(),
      ),
    ).toEqual(subject);
    await send(page, 'Продолжим ту же тему R-02.');
    await expect(page.getByText('Ответ завершён', { exact: true })).toHaveCount(2);
    const continued = await read();
    expect(continued.messages).toHaveLength(4);
    expect(continued.messages.slice(0, 2)).toEqual(before.messages);
    expect(continued.chat.id).toBe(chat.id);
  });
}
