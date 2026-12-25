import { fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { expect, it } from 'vitest';
import {
  proposalChoicesFixture,
  proposalFixture,
  proposalProgressFixture,
  proposalReceiptFixture,
} from '../../../../shared/api/resources/proposal-test-fixtures';
import { proposalDecisionSchema } from '../../../../shared/api/resources/proposals';
import { fixtureId } from '../../../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../../../shared/storage/session-storage';
import { ProposalPicker } from '../../creation/proposal-picker';
import { ProposalCard } from '../proposal-card';
import { chooseEvidence, setupProposalTests, show } from './proposal-test-fixtures';

const server = setupProposalTests();

it('replays the original start after a transport failure and reopening without changing its operation', async () => {
  const commands: unknown[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push(await request.json());
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json(proposalReceiptFixture({ status: 'running' }));
    }),
  );
  const first = show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Предложить изменение' }));
  await chooseEvidence();
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Запрос изменения' }),
    'Проверить исходный запрос',
  );
  await userEvent.click(screen.getByRole('checkbox'));
  await userEvent.click(screen.getByRole('button', { name: 'Получить предложение' }));
  await screen.findByRole('alert');
  first.unmount();
  show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Проверить / повторить предложение' }));
  expect(await screen.findByText('Предложение сохранено в истории чата.')).toBeVisible();
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
});

it('replays an unresolved legacy start with the original payload when Git HEADs were absent', async () => {
  const legacy = {
    operation_id: fixtureId('legacy-start'),
    request_text: 'Сохранённая команда',
    expected_version: 7,
    expected_digest: proposalChoicesFixture.base_digest,
    requirement_id: fixtureId('requirement'),
    requirement_revision: 3,
    view_id: fixtureId('view'),
    confirm_evidence: true,
    parent_proposal_id: null,
    feedback: null,
  };
  const commands: unknown[] = [];
  sessionStore.set('pending-proposal:task:chat:new', JSON.stringify(legacy));
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json(proposalReceiptFixture({ status: 'running' }));
    }),
  );

  show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Проверить / повторить предложение' }));

  expect(await screen.findByText('Предложение сохранено в истории чата.')).toBeVisible();
  expect(commands).toEqual([legacy]);
});

it('requires a rejection reason and persists the server decision', async () => {
  let saved = proposalFixture;
  const commands: unknown[] = [];
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () => HttpResponse.json(saved)),
    http.get('/api/tasks/:task/proposals/:proposal/status', () =>
      HttpResponse.json(proposalProgressFixture(saved.status)),
    ),
    http.post('/api/tasks/:task/proposals/:proposal/reject', async ({ request }) => {
      commands.push(await request.json());
      saved = {
        ...proposalFixture,
        status: 'rejected',
        reason: 'Не подходит граница ответственности',
        actions: [],
      };
      return HttpResponse.json(proposalReceiptFixture({ status: saved.status }));
    }),
  );
  const first = show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Отклонить' }));
  expect(screen.getByRole('button', { name: 'Подтвердить отклонение' })).toBeDisabled();
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Причина отклонения' }),
    'Не подходит граница ответственности',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Подтвердить отклонение' }));
  expect(await screen.findByText('Отклонено')).toBeVisible();
  const rejected = proposalDecisionSchema.parse(commands[0]);
  expect(rejected.operation_id).toEqual(expect.any(String));
  expect(commands).toEqual([
    {
      operation_id: rejected.operation_id,
      expected_review_digest: proposalFixture.review_digest,
      expected_version: 7,
      reason: 'Не подходит граница ответственности',
    },
  ]);
  first.unmount();
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(await screen.findByText('Не подходит граница ответственности')).toBeVisible();
  expect(screen.getByText(/Архитектор демо/)).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Отклонить' })).not.toBeInTheDocument();
});

it('restores an unsent rejection reason when the historical card is reopened', async () => {
  const first = show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Отклонить' }));
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Причина отклонения' }),
    'Нужно уточнить границу',
  );
  first.unmount();
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Отклонить' }));
  expect(screen.getByRole('textbox', { name: 'Причина отклонения' })).toHaveValue(
    'Нужно уточнить границу',
  );
});

it('recovers a committed rejection after a lost response using its original reviewed command', async () => {
  let saved = proposalFixture;
  const commands: unknown[] = [];
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () => HttpResponse.json(saved)),
    http.get('/api/tasks/:task/proposals/:proposal/status', () =>
      HttpResponse.json(proposalProgressFixture(saved.status)),
    ),
    http.post('/api/tasks/:task/proposals/:proposal/reject', async ({ request }) => {
      commands.push(await request.json());
      saved = {
        ...proposalFixture,
        status: 'rejected',
        reason: 'Требуется другая граница',
        actions: [],
      };
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json(proposalReceiptFixture({ status: saved.status }));
    }),
  );
  const first = show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Отклонить' }));
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Причина отклонения' }),
    'Требуется другая граница',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Подтвердить отклонение' }));
  await screen.findByRole('alert');
  first.unmount();
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(await screen.findByText('Отклонено')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Отклонить' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Проверить / повторить решение' }));
  await waitFor(() =>
    expect(
      screen.queryByRole('button', { name: 'Проверить / повторить решение' }),
    ).not.toBeInTheDocument(),
  );
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  expect(await screen.findByText('Требуется другая граница')).toBeVisible();
});

it('keeps invalid text editable after a definitive validation error instead of trapping it in replay', async () => {
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', () =>
      HttpResponse.json(
        { detail: [{ loc: ['body', 'request_text'], type: 'string_too_long' }] },
        { status: 422 },
      ),
    ),
  );
  show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Предложить изменение' }));
  await chooseEvidence();
  const input = screen.getByRole('textbox', { name: 'Запрос изменения' });
  fireEvent.change(input, { target: { value: 'Я'.repeat(4001) } });
  await userEvent.click(screen.getByRole('checkbox'));
  await userEvent.click(screen.getByRole('button', { name: 'Получить предложение' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('4 000');
  expect(input).toBeEnabled();
  expect(input).toHaveValue('Я'.repeat(4001));
  expect(
    screen.queryByRole('button', { name: 'Проверить / повторить предложение' }),
  ).not.toBeInTheDocument();
});
