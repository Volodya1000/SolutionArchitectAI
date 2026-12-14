import { createHash, randomUUID } from 'node:crypto';
import { expect, type Page } from '@playwright/test';
import { z } from 'zod';
import {
  zDraftView,
  zProjectSummary,
  zTaskBinding,
  zTaskArchitectureStatus,
  zProposalView,
  zProposalCommand,
  zProposalReceipt,
} from '../src/shared/api/generated/zod.gen';

export const brd =
  'Система должна сохранять поступившие платёжные поручения для последующей сверки. Архив поручений хранит исходный номер, дату поступления, сумму и получателя каждого платежа, чтобы архитектор мог проверить полноту обработки после восстановления связи и сопоставить повторно поступившие документы с уже сохранёнными поручениями без потери исходных реквизитов.';
export type Task = z.infer<typeof zTaskBinding>;
export type Proposal = z.infer<typeof zProposalView>;

export async function cleanTask(page: Page): Promise<Task> {
  const response = await page.request.get('/api/projects');
  expect(response.ok()).toBe(true);
  const projects = z.array(zProjectSummary).parse(await response.json());
  const project = projects[0];
  if (!project) throw new Error('Prepare an empty repository before the test');
  const created = await page.request.post(`/api/projects/${project.project_id}/tasks`, {
    data: { operation_id: randomUUID(), title: 'Свой BRD → первое предложение' },
  });
  expect(created.status()).toBe(201);
  const task = zTaskBinding.parse(await created.json());
  expect((await page.request.get(`/api/tasks/${task.task_id}/architecture-draft`)).status()).toBe(
    404,
  );
  return task;
}
export async function architectureState(page: Page, root: string) {
  const draftResponse = await page.request.get(`${root}/architecture-draft`);
  const statusResponse = await page.request.get(`${root}/architecture`);
  expect(draftResponse.ok()).toBe(true);
  expect(statusResponse.ok()).toBe(true);
  const draft = zDraftView.parse(await draftResponse.json());
  const status = zTaskArchitectureStatus.parse(await statusResponse.json());
  return {
    version: draft.version,
    digest: createHash('sha256')
      .update(draft.canonical_json ?? '')
      .digest('hex'),
    head: status.observed_head,
  };
}
export async function uploadAndImport(page: Page, task: Task) {
  await page.goto(`/tasks/${task.task_id}/documents`);
  await page.getByLabel('Новый документ', { exact: true }).setInputFiles({
    name: 'payments-brd.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from(brd),
  });
  await page.getByRole('button', { name: 'Загрузить документ', exact: true }).click();
  await page.getByRole('checkbox', { name: 'Выбрать последнюю версию payments-brd.md' }).check();
  await page.getByRole('button', { name: 'Извлечь требования', exact: true }).click();
  const entry = page.getByRole('link', { name: 'Перейти к проектированию' });
  await expect(entry).toBeVisible({ timeout: 90_000 });
  await entry.focus();
  await page.keyboard.press('Enter');
  const runId = new URL(page.url()).searchParams.get('run');
  await page
    .getByRole('checkbox', { name: 'Использовать анализ и этот цикл как основание' })
    .check();
  const imported = page.waitForResponse(
    (response) =>
      response.url().endsWith('/import-analysis') && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Принять анализ в черновик', exact: true }).click();
  const response = await imported;
  expect(response.status()).toBe(200);
  const basis = zDraftView.parse(await response.json());
  expect(basis.model?.analysis?.run_id).toBe(runId);
  expect(basis.model?.requirements).toHaveLength(1);
  expect(basis.model?.requirements[0]?.original_text).toBe(brd);
  return basis;
}
export async function readyProposal(page: Page, root: string, id: string): Promise<Proposal> {
  await expect
    .poll(
      async () =>
        zProposalView.parse(await (await page.request.get(`${root}/proposals/${id}`)).json())
          .status,
      { timeout: 30_000 },
    )
    .toBe('ready');
  return zProposalView.parse(await (await page.request.get(`${root}/proposals/${id}`)).json());
}
export async function rejectProposal(
  page: Page,
  root: string,
  proposal: Proposal,
  reason = 'Нужно точнее объяснить стоимость сопровождения отдельного компонента.',
) {
  await page.getByRole('button', { name: 'Отклонить', exact: true }).click();
  await page.getByRole('textbox', { name: 'Причина отклонения' }).fill(reason);
  const rejected = page.waitForResponse(
    (response) => response.url().endsWith('/reject') && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Подтвердить отклонение' }).click();
  const response = await rejected;
  expect(response.status()).toBe(200);
  const receipt = zProposalReceipt.parse(await response.json());
  const command = zProposalCommand.parse(response.request().postDataJSON());
  const replay = await page.request.post(`${root}/proposals/${proposal.proposal_id}/reject`, {
    data: command,
  });
  expect(replay.status()).toBe(200);
  expect(await replay.json()).toEqual(receipt);
  await expect(page.getByText('Отклонено', { exact: true })).toBeVisible();
  return { command, receipt };
}
export async function acceptChild(page: Page, root: string, child: Proposal) {
  const accepted = page.waitForResponse(
    (response) => response.url().endsWith('/accept') && response.request().method() === 'POST',
  );
  const button = page.getByRole('button', { name: 'Принять в черновик', exact: true });
  await button.focus();
  await page.keyboard.press('Enter');
  const response = await accepted;
  expect(response.status()).toBe(200);
  const receipt = zProposalView.parse(await response.json());
  const command = zProposalCommand.parse(response.request().postDataJSON());
  const replay = await page.request.post(`${root}/proposals/${child.proposal_id}/accept`, {
    data: command,
  });
  expect(replay.status()).toBe(200);
  expect(await replay.json()).toEqual(receipt);
  await expect(page.getByText('Принято в черновик', { exact: true })).toBeVisible();
  return { receipt, command };
}
export async function firstDesign(page: Page, root: string, submit = 'Предложить первый проект') {
  const started = page.waitForResponse(
    (response) => response.url().endsWith('/proposals') && response.request().method() === 'POST',
  );
  const button = page.getByRole('button', { name: submit, exact: true });
  await expect(button).toBeEnabled();
  await button.focus();
  await page.keyboard.press('Enter');
  const response = await started;
  expect(response.status()).toBe(202);
  const receipt = zProposalReceipt.parse(await response.json());
  await expect(page).toHaveURL(new RegExp('/proposals/' + receipt.proposal_id + '$'));
  const proposal = await readyProposal(page, root, receipt.proposal_id);
  await expect(page.getByRole('button', { name: 'Изменить состав' })).toBeVisible();
  return proposal;
}
