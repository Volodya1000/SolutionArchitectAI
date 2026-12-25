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
import { fixtureId } from '../../../../shared/api/resources/test-network-fixtures';
import { ProposalForm } from '../../creation/proposal-form';
import { ProposalCard } from '../proposal-card';
import { chooseEvidence, setupProposalTests, show } from './proposal-test-fixtures';

const server = setupProposalTests();

it.each([true, false])(
  'lets a revised proposal explicitly include or omit its historic sketch: %s',
  async (includeSketch) => {
    const sourceSketchId = fixtureId('historic-sketch');
    const parent = { ...proposalFixture, source_sketch_id: sourceSketchId };
    const commands: unknown[] = [];
    server.use(
      http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
        commands.push(await request.json());
        return HttpResponse.json(proposalReceiptFixture({ status: 'running' }));
      }),
    );
    show(<ProposalForm taskId="task" chatId="chat" parent={parent} />);
    const choice = screen.getByRole('checkbox', {
      name: 'Использовать исходный эскиз предложения',
    });
    expect(choice).toBeChecked();
    if (!includeSketch) await userEvent.click(choice);
    await userEvent.type(
      screen.getByRole('textbox', { name: 'Что исправить' }),
      'Учесть новую редакцию модели.',
    );
    await chooseEvidence();
    await userEvent.click(
      screen.getByRole('checkbox', { name: 'Использовать как основание для этого предложения' }),
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'Получить исправленное предложение' }),
    );
    await screen.findByText('Предложение сохранено в истории чата.');
    expect(commands).toEqual([
      expect.objectContaining({
        source_sketch_id: includeSketch ? sourceSketchId : null,
        parent_proposal_id: parent.proposal_id,
        expected_version: proposalChoicesFixture.base_version,
      }),
    ]);
  },
);

it('recovers a changed-base sketch rejection by explicitly omitting it and reconfirming evidence', async () => {
  const sourceSketchId = fixtureId('stale-sketch');
  const parent = { ...proposalFixture, source_sketch_id: sourceSketchId };
  const currentChoices = {
    ...proposalChoicesFixture,
    base_version: 8,
    base_digest: 'd'.repeat(64),
  };
  const commands: unknown[] = [];
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json(currentChoices),
    ),
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push(await request.json());
      return commands.length === 1
        ? HttpResponse.json({ code: 'sketch_proposal_base_mismatch' }, { status: 409 })
        : HttpResponse.json(proposalReceiptFixture({ status: 'running' }));
    }),
  );
  show(<ProposalForm taskId="task" chatId="chat" parent={parent} />);
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Что исправить' }),
    'Пересмотреть решение по новой базе.',
  );
  await chooseEvidence();
  const confirm = screen.getByRole('checkbox', {
    name: 'Использовать как основание для этого предложения',
  });
  const submit = screen.getByRole('button', { name: 'Получить исправленное предложение' });
  await userEvent.click(confirm);
  await userEvent.click(submit);
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Выбранный эскиз относится к другой базе.',
  );
  await userEvent.click(
    screen.getByRole('checkbox', { name: 'Использовать исходный эскиз предложения' }),
  );
  expect(submit).toBeDisabled();
  await userEvent.click(confirm);
  await userEvent.click(submit);
  await screen.findByText('Предложение сохранено в истории чата.');
  expect(commands).toEqual([
    expect.objectContaining({ source_sketch_id: sourceSketchId, expected_version: 8 }),
    expect.objectContaining({
      source_sketch_id: null,
      expected_version: 8,
      confirm_evidence: true,
    }),
  ]);
});

it('creates a separate revision linked to its parent with feedback and fresh evidence confirmation', async () => {
  const commands: unknown[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json(
        proposalReceiptFixture({
          proposal_id: fixtureId('child'),
          parent_proposal_id: proposalFixture.proposal_id,
          status: 'running',
        }),
      );
    }),
  );
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Исправить' }));
  await chooseEvidence();
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Что исправить' }),
    'Сравнить стоимость сопровождения',
  );
  const start = screen.getByRole('button', { name: 'Получить исправленное предложение' });
  expect(start).toBeDisabled();
  await userEvent.click(screen.getByRole('checkbox'));
  await userEvent.click(start);
  await screen.findByText('Предложение сохранено в истории чата.');
  expect(commands).toEqual([
    expect.objectContaining({
      parent_proposal_id: proposalFixture.proposal_id,
      feedback: 'Сравнить стоимость сопровождения',
      expected_version: 7,
      confirm_evidence: true,
    }),
  ]);
  expect(screen.getByText(proposalFixture.alternative!)).not.toBeVisible();
  await userEvent.click(screen.getByText('Аргументы и альтернатива'));
  expect(screen.getByText(proposalFixture.alternative!)).toBeVisible();
});

it('closes the revision command when a refreshed card no longer permits revision', async () => {
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Исправить' }));
  await chooseEvidence();
  expect(screen.getByRole('button', { name: 'Получить исправленное предложение' })).toBeVisible();
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal/status', () =>
      HttpResponse.json(proposalProgressFixture('superseded')),
    ),
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({ ...proposalFixture, status: 'superseded', actions: [] }),
    ),
  );
  await userEvent.click(screen.getByRole('button', { name: 'Обновить предложение' }));
  await screen.findByText('Заменено исправленным предложением');
  expect(
    screen.queryByRole('button', { name: 'Получить исправленное предложение' }),
  ).not.toBeInTheDocument();
});
