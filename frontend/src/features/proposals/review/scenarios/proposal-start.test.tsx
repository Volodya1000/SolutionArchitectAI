import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { expect, it } from 'vitest';
import type { DiscussionBinding } from '../../../../shared/api/resources/discussions';
import {
  proposalChoicesFixture,
  proposalReceiptFixture,
} from '../../../../shared/api/resources/proposal-test-fixtures';
import { startProposalSchema } from '../../../../shared/api/resources/proposals';
import { scopeKey } from '../../../../shared/api/scope/task-address';
import { fixtureId } from '../../../../shared/api/resources/test-network-fixtures';
import { ProposalForm } from '../../creation/proposal-form';
import { ProposalPicker } from '../../creation/proposal-picker';
import { chooseEvidence, setupProposalTests, show } from './proposal-test-fixtures';

const server = setupProposalTests();

it('shows the linked unresolved question and prevents generation', async () => {
  const question = 'Какой компонент отвечает за восстановление загрузки?';
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json({
        ...proposalChoicesFixture,
        requirements: proposalChoicesFixture.requirements.map((requirement) => ({
          ...requirement,
          blockers: [question],
        })),
      }),
    ),
  );
  show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Предложить изменение' }));
  await chooseEvidence();
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Запрос изменения' }),
    'Выбрать исполнителя',
  );
  await userEvent.click(screen.getByRole('checkbox'));
  expect(screen.getByRole('alert')).toHaveTextContent(question);
  expect(screen.getByRole('button', { name: 'Получить предложение' })).toBeDisabled();
});

it('requires explicit confirmation of the exact requirement revision before starting', async () => {
  const commands: unknown[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json(proposalReceiptFixture({ status: 'running' }));
    }),
  );
  show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Предложить изменение' }));
  await chooseEvidence();
  expect(screen.getByText('Редакция требования №3')).toBeVisible();
  expect(screen.getByText('Загрузка завершается за минуту.')).toBeVisible();
  const source = screen.getByRole('link', { name: 'BRD § 2' });
  expect(source).toHaveAttribute(
    'href',
    `/api/tasks/task/architecture-draft/revisions/7/sources/${fixtureId('source')}/parsed`,
  );
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Запрос изменения' }),
    'Назначить загрузчик',
  );
  const start = screen.getByRole('button', { name: 'Получить предложение' });
  expect(start).toBeDisabled();
  await userEvent.click(
    screen.getByRole('checkbox', { name: 'Использовать как основание для этого предложения' }),
  );
  await userEvent.click(start);
  expect(await screen.findByText('Предложение сохранено в истории чата.')).toBeVisible();
  const started = startProposalSchema.parse(commands[0]);
  expect(started.operation_id).toEqual(expect.any(String));
  expect(commands).toEqual([
    {
      operation_id: started.operation_id,
      request_text: 'Назначить загрузчик',
      expected_version: 7,
      expected_digest: proposalChoicesFixture.base_digest,
      expected_base_head: 'a'.repeat(40),
      expected_observed_head: 'b'.repeat(40),
      requirement_id: fixtureId('requirement'),
      requirement_revision: 3,
      view_id: fixtureId('view'),
      confirm_evidence: true,
      parent_proposal_id: null,
      feedback: null,
      design_scope: 'component_responsibility',
      data_subject_id: null,
      interaction_subject_id: null,
    },
  ]);
});

it('prepares a targeted data-flow change with a readable request and an honest historical base notice', async () => {
  const commands: unknown[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json(proposalReceiptFixture({ status: 'running' }));
    }),
  );
  const targetId = fixtureId('reference-flow');
  show(
    <ProposalForm
      taskId="task"
      chatId="chat"
      context={{
        subjectId: targetId,
        targetId,
        request: 'Перенести загрузку справочника на 06:05 UTC',
        viewId: fixtureId('view'),
        version: 6,
        designScope: 'data_flows',
      }}
    />,
  );
  await chooseEvidence();
  expect(screen.getByRole('textbox', { name: 'Запрос изменения' })).toHaveValue(
    'Перенести загрузку справочника на 06:05 UTC',
  );
  expect(screen.getByText(/Предложение будет подготовлено к текущему черновику №7/)).toBeVisible();
  expect(screen.queryByText(targetId)).not.toBeInTheDocument();
  await userEvent.click(
    screen.getByRole('checkbox', { name: 'Использовать как основание для этого предложения' }),
  );
  await userEvent.click(screen.getByRole('button', { name: 'Получить предложение' }));
  await screen.findByText('Предложение сохранено в истории чата.');
  expect(commands).toEqual([
    expect.objectContaining({
      design_scope: 'data_flows',
      data_subject_id: targetId,
      expected_version: 7,
      view_id: fixtureId('view'),
      request_text: 'Перенести загрузку справочника на 06:05 UTC',
    }),
  ]);
});

it.each(['data_flows', 'interactions'] as const)(
  'keeps the persisted %s discussion scope and target when proposing from the chat toolbar',
  async (designScope) => {
    const commands: unknown[] = [];
    server.use(
      http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
        commands.push(await request.json());
        return HttpResponse.json(proposalReceiptFixture({ status: 'running' }));
      }),
    );
    const target = fixtureId('directory-flow');
    const discussion: DiscussionBinding = {
      chat_id: fixtureId('chat'),
      kind: 'model_data',
      title: 'Получение справочника',
      analysis_id: null,
      requirement_id: null,
      version_id: null,
      fragment_id: null,
      version_ids: [],
      history_id: null,
      decision_id: null,
      draft_version: 6,
      backlink: '/model',
      model_source: { kind: 'draft', version: 6, digest: 'a'.repeat(64) },
      model_subject_id: target,
      model_design_scope: designScope,
      model_view_id: fixtureId('view'),
    };
    show(<ProposalPicker taskId="task" chatId="chat" discussion={discussion} />);
    await userEvent.click(screen.getByRole('button', { name: 'Предложить изменение' }));
    await chooseEvidence();
    expect(screen.getByRole('textbox', { name: 'Запрос изменения' })).toHaveDisplayValue(
      /Получение справочника/,
    );
    expect(screen.queryByText(target)).not.toBeInTheDocument();
    expect(
      screen.getByText(/Предложение будет подготовлено к текущему черновику №7/),
    ).toBeVisible();
    await userEvent.click(
      screen.getByRole('checkbox', { name: 'Использовать как основание для этого предложения' }),
    );
    await userEvent.click(screen.getByRole('button', { name: 'Получить предложение' }));
    await screen.findByText('Предложение сохранено в истории чата.');
    expect(commands).toEqual([
      expect.objectContaining({
        design_scope: designScope,
        data_subject_id: designScope === 'data_flows' ? target : null,
        interaction_subject_id: designScope === 'interactions' ? target : null,
        view_id: fixtureId('view'),
        expected_version: 7,
      }),
    ]);
  },
);

it('explains stale choices and permits reloading without losing the request', async () => {
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', () =>
      HttpResponse.json({ code: 'proposal_stale', message: 'Base moved' }, { status: 409 }),
    ),
  );
  show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Предложить изменение' }));
  await chooseEvidence();
  await userEvent.type(screen.getByRole('textbox', { name: 'Запрос изменения' }), 'Мой запрос');
  await userEvent.click(screen.getByRole('checkbox'));
  await userEvent.click(screen.getByRole('button', { name: 'Получить предложение' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('База предложения изменилась');
  await userEvent.click(screen.getByRole('button', { name: 'Обновить основания' }));
  await waitFor(() => expect(screen.getByRole('checkbox')).not.toBeChecked());
  expect(screen.getByRole('textbox', { name: 'Запрос изменения' })).toHaveValue('Мой запрос');
});

it('requires confirmation again if the loaded requirement revision changes in the background', async () => {
  const { client } = show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Предложить изменение' }));
  await chooseEvidence();
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Запрос изменения' }),
    'Сохранённый запрос',
  );
  await userEvent.click(screen.getByRole('checkbox'));
  expect(screen.getByRole('button', { name: 'Получить предложение' })).toBeEnabled();
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json({
        ...proposalChoicesFixture,
        base_version: 8,
        base_digest: 'b'.repeat(64),
        requirements: [
          { ...proposalChoicesFixture.requirements[0]!, revision: 4, text: 'Уточнённое основание' },
        ],
      }),
    ),
  );
  await client.invalidateQueries({ queryKey: [...scopeKey, 'proposal-choices'] });
  expect(await screen.findByText('Уточнённое основание')).toBeVisible();
  expect(screen.getByRole('checkbox')).not.toBeChecked();
  expect(screen.getByRole('button', { name: 'Получить предложение' })).toBeDisabled();
  expect(screen.getByRole('textbox', { name: 'Запрос изменения' })).toHaveValue(
    'Сохранённый запрос',
  );
});

it.each([
  {
    code: 'source_pin_unverifiable',
    text: 'Обязательный источник недоступен или не прошёл проверку',
  },
  { code: 'proposal_question_open', text: 'Остался открытый вопрос по выбранному требованию' },
  { code: 'proposal_base_unavailable', text: 'База задачи требует подготовки или проверки' },
])('explains $code as a concrete prerequisite', async ({ code, text }) => {
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json({ code }, { status: 409 }),
    ),
  );
  show(<ProposalPicker taskId="task" chatId="chat" />);
  await userEvent.click(screen.getByRole('button', { name: 'Предложить изменение' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(text);
  expect(screen.queryByRole('button', { name: 'Получить предложение' })).not.toBeInTheDocument();
});
