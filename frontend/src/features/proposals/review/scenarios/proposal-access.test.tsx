import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { expect, it } from 'vitest';
import {
  proposalChoicesFixture,
  proposalFixture,
  proposalProgressFixture,
  proposalReceiptFixture,
} from '../../../../shared/api/resources/proposal-test-fixtures';
import { type ProposalProgress } from '../../../../shared/api/resources/proposals';
import { ProposalPicker } from '../../creation/proposal-picker';
import { ProposalCard } from '../proposal-card';
import { chooseEvidence, setupProposalTests, show } from './proposal-test-fixtures';

const server = setupProposalTests();

it('explains missing write permission before exposing a proposal command', async () => {
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json({ code: 'permission_denied' }, { status: 403 }),
    ),
  );
  show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Предложить изменение' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Нет права изменять архитектуру');
  expect(screen.queryByRole('button', { name: 'Получить предложение' })).not.toBeInTheDocument();
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json(proposalChoicesFixture),
    ),
  );
  await userEvent.click(screen.getByRole('button', { name: 'Обновить основания' }));
  expect(await screen.findByRole('button', { name: 'Получить предложение' })).toBeDisabled();
});

it('hides previously loaded evidence when the choices refresh is denied', async () => {
  show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Предложить изменение' }));
  await chooseEvidence();
  const request = screen.getByRole('textbox', { name: 'Запрос изменения' });
  await userEvent.type(request, 'Сохранённый запрос');
  expect(screen.getByRole('link', { name: 'BRD § 2' })).toBeVisible();
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json({ code: 'permission_denied' }, { status: 403 }),
    ),
  );

  await userEvent.click(screen.getByRole('button', { name: 'Обновить основания' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('Нет права изменять архитектуру');
  expect(screen.queryByRole('link', { name: 'BRD § 2' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Получить предложение' })).not.toBeInTheDocument();
  expect(request).toHaveValue('Сохранённый запрос');
});

it.each([403, 503])(
  'hides cached protected proposal content after an HTTP %d reload error',
  async (status) => {
    server.use(
      http.get('/api/tasks/:task/proposals/:proposal', () => HttpResponse.json(proposalFixture)),
    );
    show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
    await userEvent.click(await screen.findByText('Аргументы и альтернатива'));
    expect(screen.getByText(proposalFixture.alternative!)).toBeVisible();
    await userEvent.click(screen.getByText('Изменения модели (2)'));
    expect(screen.getByText('Загрузчик отвечает за R-01.')).toBeVisible();
    server.use(
      http.get('/api/tasks/:task/proposals/:proposal', () =>
        HttpResponse.json(
          { code: 'source_pin_unverifiable', message: 'Source unavailable' },
          { status },
        ),
      ),
    );
    await userEvent.click(screen.getByRole('button', { name: 'Обновить предложение' }));
    await screen.findByRole('alert');
    expect(screen.getByText('Готово к рассмотрению')).toBeVisible();
    expect(screen.queryByText(proposalFixture.request_text)).not.toBeInTheDocument();
    expect(screen.queryByText(proposalFixture.alternative!)).not.toBeInTheDocument();
    expect(screen.queryByText('Загрузчик отвечает за R-01.')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Исправить' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Отклонить' })).not.toBeInTheDocument();
  },
);

it('cancels a running proposal from safe status when its protected details are inaccessible', async () => {
  let status: ProposalProgress['status'] = 'running';
  const commands: unknown[] = [];
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal/status', () =>
      HttpResponse.json(proposalProgressFixture(status)),
    ),
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json(
        { code: 'source_pin_unverifiable', message: 'Source unavailable' },
        { status: 403 },
      ),
    ),
    http.post('/api/tasks/:task/proposals/:proposal/cancel', async ({ request }) => {
      commands.push(await request.json());
      status = 'cancelled';
      return HttpResponse.json(proposalReceiptFixture({ status }));
    }),
  );
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(await screen.findByRole('alert')).toBeVisible();
  expect(screen.queryByText(proposalFixture.request_text)).not.toBeInTheDocument();
  await userEvent.click(await screen.findByRole('button', { name: 'Отменить предложение' }));
  expect(await screen.findByText('Предложение отменено')).toBeVisible();
  expect(commands).toEqual([
    expect.objectContaining({ expected_version: 7, expected_review_digest: null, reason: null }),
  ]);
  expect(screen.queryByRole('button', { name: 'Отменить предложение' })).not.toBeInTheDocument();
});
