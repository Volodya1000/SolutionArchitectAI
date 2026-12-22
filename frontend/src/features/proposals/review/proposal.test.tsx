import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import type { DiscussionBinding } from '../../../shared/api/resources/discussions';
import {
  proposalChoicesFixture,
  proposalFixture,
  proposalProgressFixture,
  proposalReceiptFixture,
} from '../../../shared/api/resources/proposal-test-fixtures';
import type { ProposalProgress } from '../../../shared/api/resources/proposals';
import { scopeKey } from '../../../shared/api/scope/task-address';
import { fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../../shared/storage/session-storage';
import { ProposalForm } from '../creation/proposal-form';
import { ProposalPicker } from '../creation/proposal-picker';
import { ProposalCard } from './proposal-card';

const server = setupServer(
  http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
    HttpResponse.json(proposalChoicesFixture),
  ),
  http.post('/api/tasks/:task/chats/:chat/proposals', () =>
    HttpResponse.json(proposalReceiptFixture({ status: 'running' })),
  ),
  http.get('/api/tasks/:task/proposals/:proposal', () => HttpResponse.json(proposalFixture)),
  http.get('/api/tasks/:task/proposals/:proposal/status', () =>
    HttpResponse.json(proposalProgressFixture()),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});
afterAll(() => server.close());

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

function show(content: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    client,
    ...render(<QueryClientProvider client={client}>{content}</QueryClientProvider>),
  };
}

async function chooseEvidence() {
  await userEvent.selectOptions(
    await screen.findByRole('combobox', { name: 'Требование' }),
    fixtureId('requirement'),
  );
  await userEvent.selectOptions(
    screen.getByRole('combobox', { name: 'Логический вид' }),
    fixtureId('view'),
  );
}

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
  const started = commands[0] as Record<string, unknown>;
  expect(started['operation_id']).toEqual(expect.any(String));
  expect(commands).toEqual([
    {
      operation_id: started['operation_id'],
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

it('shows the frozen source, alternative, complete before/after and only server-permitted actions', async () => {
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(await screen.findByRole('heading', { name: proposalFixture.request_text })).toBeVisible();
  expect(screen.getByText(proposalFixture.request_text, { selector: 'p' })).not.toBeVisible();
  await userEvent.click(screen.getByText('Запрос архитектора'));
  expect(screen.getByText(proposalFixture.request_text, { selector: 'p' })).toBeVisible();
  expect(screen.getByText(proposalFixture.alternative!)).not.toBeVisible();
  await userEvent.click(screen.getByText('Аргументы и альтернатива'));
  expect(screen.getByText(proposalFixture.alternative!)).toBeVisible();
  expect(screen.getByRole('link', { name: 'BRD § 2' })).toHaveAttribute(
    'href',
    `/api/tasks/task/architecture-draft/revisions/7/sources/${fixtureId('source')}/parsed`,
  );
  await userEvent.click(screen.getByText('Изменения модели (2)'));
  const changed = screen.getByRole('region', { name: 'Вид / nodes' });
  expect(within(changed).getByText('Сервис запросов', { exact: true })).toBeVisible();
  expect(within(changed).getByText('Сервис запросов Загрузчик')).toBeVisible();
  expect(screen.getByText('Проверены каталог и обязательное правило ARCH-02.')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Отклонить' })).toBeEnabled();
  expect(screen.getByRole('button', { name: 'Исправить' })).toBeEnabled();
  expect(screen.queryByRole('button', { name: /Принять/ })).not.toBeInTheDocument();
  await userEvent.click(screen.getByText('Технические сведения предложения'));
  expect(screen.getByText(`Digest базы: ${proposalFixture.base_digest}`)).toBeVisible();
});

it('uses the request subject as the title and preserves the complete schedule in the original request', async () => {
  const request = 'Назначить исполнителя R-02: справочник загружается в 06:00 и готов до 06:15.';
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({ ...proposalFixture, request_text: request }),
    ),
  );
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(await screen.findByRole('heading', { name: 'Назначить исполнителя R-02' })).toBeVisible();
  expect(screen.getByText(request, { selector: 'p' })).not.toBeVisible();
  await userEvent.click(screen.getByText('Запрос архитектора'));
  expect(screen.getByText(request, { selector: 'p' })).toBeVisible();
});

it('preserves a literal requirement row inside rationale code', async () => {
  const row = '| R-02 | Загрузка в 06:00; завершение до 06:15. |';
  const code = `\`\`\`text\n${row}\n\`\`\``;
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        requirement: { ...proposalFixture.requirement, code: 'R-02', text: row },
        rationale: `Проверьте исходный пример:\n${code}`,
      }),
    ),
  );
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(
    await screen.findByText(code, { exact: true, collapseWhitespace: false, trim: false }),
  ).toBeVisible();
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
  const rejected = commands[0] as Record<string, unknown>;
  expect(rejected['operation_id']).toEqual(expect.any(String));
  expect(commands).toEqual([
    {
      operation_id: rejected['operation_id'],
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

it('polls progress while running and rereads protected details when the attempt finishes', async () => {
  let progressReads = 0;
  let reviewReads = 0;
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal/status', () => {
      progressReads++;
      return HttpResponse.json(
        proposalProgressFixture(progressReads < 3 ? 'running' : 'needs_input'),
      );
    }),
    http.get('/api/tasks/:task/proposals/:proposal', () => {
      reviewReads++;
      return HttpResponse.json(
        progressReads < 3
          ? {
              ...proposalFixture,
              status: 'running',
              rationale: null,
              alternative: null,
              diff: [],
              actions: ['cancel'],
            }
          : {
              ...proposalFixture,
              status: 'needs_input',
              question: 'Кто владеет загрузчиком?',
              diff: [],
              actions: ['revise'],
            },
      );
    }),
  );
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(await screen.findByText('ИИ готовит предложение…')).toBeVisible();
  expect(screen.getByText(/Результат появится здесь автоматически/)).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Обновить предложение' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Отменить предложение' })).toBeEnabled();
  expect(await screen.findByText('Кто владеет загрузчиком?', {}, { timeout: 4000 })).toBeVisible();
  expect(progressReads).toBe(3);
  expect(reviewReads).toBe(2);
  expect(screen.queryByText('Изменения модели (0)')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /Принять/ })).not.toBeInTheDocument();
});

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

it('associates each claim with its exact rule or related requirement evidence and frozen source', async () => {
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        evidence: [
          {
            claim: 'Загрузка отделена от обслуживания запросов.',
            ref: 'RULE1',
            analysis_ref: null,
            kind: 'rule',
            entity_id: fixtureId('rule'),
            revision: 2,
            quote: 'Обязанности загрузки и обслуживания запросов должны быть разделены.',
            sources: [
              {
                id: fixtureId('rules-source'),
                quote: 'ARCH-02: отделить загрузку от запросов.',
                locator: 'Каталог и правила § ARCH-02',
                view_url: null,
              },
            ],
          },
          {
            claim: 'Минутная цель не действует при восстановлении.',
            ref: 'REQ2',
            analysis_ref: null,
            kind: 'requirement',
            entity_id: fixtureId('exception'),
            revision: 5,
            quote: 'Во время восстановления допустима задержка до часа.',
            sources: [
              {
                id: fixtureId('exception-source'),
                quote: 'R-06: исключение при восстановлении.',
                locator: 'BRD § R-06',
                view_url: null,
              },
            ],
          },
        ],
        coverage: [
          'Каталог текущей модели рассмотрен целиком.',
          'Внешние системы не входят в рассмотрение.',
        ],
        model_profile:
          '{"model":"local-design","structured_mode":"native_json_schema","output_limit":2048}',
      }),
    ),
  );
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  const evidence = await screen.findByRole('region', { name: 'Основания утверждений' });
  await userEvent.click(within(evidence).getByText('Основания утверждений (2)'));
  const rule = within(evidence).getByRole('region', {
    name: 'Загрузка отделена от обслуживания запросов.',
  });
  expect(
    within(rule).getByText('Обязанности загрузки и обслуживания запросов должны быть разделены.'),
  ).toBeVisible();
  expect(within(rule).getByText('Правило · редакция №2')).toBeVisible();
  await userEvent.click(within(rule).getByText('Предметная ссылка'));
  expect(within(rule).getByText('Ссылка в контексте: RULE1')).toBeVisible();
  expect(
    within(rule).getByRole('link', { name: 'Открыть цитату · Каталог и правила § ARCH-02' }),
  ).toHaveAttribute(
    'href',
    `/api/tasks/task/architecture-draft/revisions/7/sources/${fixtureId('rules-source')}/parsed`,
  );
  expect(within(rule).queryByText('R-06: исключение при восстановлении.')).not.toBeInTheDocument();
  const related = within(evidence).getByRole('region', {
    name: 'Минутная цель не действует при восстановлении.',
  });
  expect(within(related).getByText('R-06: исключение при восстановлении.')).toBeVisible();
  expect(
    within(related).getByRole('link', { name: 'Открыть цитату · BRD § R-06' }),
  ).toHaveAttribute(
    'href',
    `/api/tasks/task/architecture-draft/revisions/7/sources/${fixtureId('exception-source')}/parsed`,
  );
  await userEvent.click(screen.getByText('Область рассмотрения'));
  expect(screen.getByText('Каталог текущей модели рассмотрен целиком.')).toBeVisible();
  expect(screen.getByText('Внешние системы не входят в рассмотрение.')).toBeVisible();
  await userEvent.click(screen.getByText('Технические сведения предложения'));
  expect(screen.getByText(/"model":"local-design"/)).toBeVisible();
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
