import { MemoryRouter } from 'react-router';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { webcrypto } from 'node:crypto';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import type {
  OperationView,
  PublicationResult,
  TaskArchitectureStatus,
} from '../../../shared/api/generated/types.gen';
import { zPublishDraft } from '../../../shared/api/generated/zod.gen';
import {
  proposalFixture,
  proposalProgressFixture,
} from '../../../shared/api/resources/proposal-test-fixtures';
import { emptyChecks, fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../../shared/storage/session-storage';
import { ProposalCard } from './proposal-card';
import { ProposalPublication } from './proposal-publication';

const taskId = fixtureId('task');
const oldHead = 'a'.repeat(40);
const newHead = 'c'.repeat(40);
const selectedCanonical = '{"id":"принятый-черновик","version":8}\n';
// Independent UTF-8 SHA-256 values, computed with Python hashlib.
const selectedDigest = '4021e0965ea3dad4e7652bb0e822ef7b3d84131c7227bb0ef0e1345d566eca73';
const publishedDigest = '84e6e833361f5ccd8f0374a390bc796eb3ecd4acfa6cb82c44872e3c906679e2';
const accepted: ProposalView = {
  ...proposalFixture,
  status: 'accepted',
  accepted_version: 8,
  accepted_digest: selectedDigest,
  actions: [],
};
const status: TaskArchitectureStatus = {
  binding: {
    task_id: taskId,
    project_id: fixtureId('project'),
    workspace_id: fixtureId('workspace'),
    repository_id: fixtureId('repo'),
    branch_ref: `refs/heads/task/${taskId}`,
    base_main_sha: 'a'.repeat(40),
    head_sha: oldHead,
    git_state: 'ready',
  },
  observed_head: oldHead,
  published_draft_version: 7,
  published_head: oldHead,
  draft_version: 8,
  draft_base: oldHead,
  pending_operations: [],
};
const publishedStatus: TaskArchitectureStatus = {
  ...status,
  binding: { ...status.binding, head_sha: newHead },
  observed_head: newHead,
  published_draft_version: 8,
  published_head: newHead,
};
let serverStatus = status;
function receipt(operationId: string): PublicationResult {
  return {
    operation_id: operationId,
    task_id: taskId,
    draft_version: 8,
    commit_sha: newHead,
    tree_sha: 'd'.repeat(40),
    model_digest: publishedDigest,
  };
}
function operation(operationId: string, completed = true): OperationView {
  return {
    operation_id: operationId,
    task_id: taskId,
    draft_version: 8,
    expected_head: oldHead,
    stage: completed ? 'completed' : 'prepared',
    outcome: completed ? 'succeeded' : 'pending',
    recovery_status: 'ready',
    inputs_ready: true,
    planned_sha: newHead,
    result: completed ? receipt(operationId) : null,
    error: null,
    diagnostic: null,
    operation_url: `/api/tasks/${taskId}/architecture/operations/${operationId}`,
  };
}
const server = setupServer(
  http.get('/api/tasks/:task/architecture-checks/runs', () => HttpResponse.json(emptyChecks)),
  http.get('/api/tasks/:task/proposals/:proposal/status', () =>
    HttpResponse.json(proposalProgressFixture()),
  ),
  http.get('/api/tasks/:task/architecture-draft/revisions/8', () =>
    HttpResponse.json({ task_id: taskId, version: 8, canonical_json: selectedCanonical }),
  ),
  http.get('/api/tasks/:task/architecture', () => HttpResponse.json(serverStatus)),
  http.get('/api/tasks/:task/proposals/:proposal', () =>
    HttpResponse.json({ ...proposalFixture, actions: ['accept'] }),
  ),
  http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
    const command = zPublishDraft.parse(await request.json());
    serverStatus = publishedStatus;
    return HttpResponse.json(receipt(command.operation_id));
  }),
);
beforeAll(() => {
  vi.stubGlobal('crypto', webcrypto);
  server.listen({ onUnhandledFrame: 'error' });
});
afterEach(() => {
  server.resetHandlers();
  serverStatus = status;
  sessionStore.clear();
});
afterAll(() => {
  server.close();
  vi.unstubAllGlobals();
});
function show(content = <ProposalPublication taskId={taskId} proposal={accepted} />) {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
        })
      }
    >
      <MemoryRouter>{content}</MemoryRouter>
    </QueryClientProvider>,
  );
}
async function publish(reason = 'Опубликовать назначение ответственности') {
  await userEvent.type(await screen.findByRole('textbox', { name: 'Причина публикации' }), reason);
  await userEvent.click(screen.getByRole('button', { name: 'Опубликовать черновик №8' }));
}

it('accepts only the reviewed proposal and requires a separate reasoned command to publish its exact version', async () => {
  const decisions: unknown[] = [];
  const publications: unknown[] = [];
  let saved: ProposalView = { ...proposalFixture, actions: ['accept'] };
  server.use(
    http.get('/api/tasks/:task/architecture-checks/runs', () =>
      HttpResponse.json({
        ...emptyChecks,
        version: 7,
        draft: { kind: 'draft', version: 7, digest: 'a'.repeat(64) },
        risks: ['Нет замера времени ответа'],
      }),
    ),
    http.get('/api/tasks/:task/proposals/:proposal/status', () =>
      HttpResponse.json(proposalProgressFixture(saved.status)),
    ),
    http.get('/api/tasks/:task/proposals/:proposal', () => HttpResponse.json(saved)),
    http.post('/api/tasks/:task/proposals/:proposal/accept', async ({ request }) => {
      decisions.push(await request.json());
      saved = accepted;
      return HttpResponse.json(accepted);
    }),
    http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
      const command = zPublishDraft.parse(await request.json());
      publications.push(command);
      serverStatus = publishedStatus;
      return HttpResponse.json(receipt(command.operation_id));
    }),
  );
  show(<ProposalCard taskId={taskId} messageId={proposalFixture.proposal_id} />);
  expect(await screen.findByRole('region', { name: 'Сводка проверок' })).toHaveTextContent(
    'Нет замера времени ответа',
  );
  await userEvent.click(await screen.findByRole('button', { name: 'Принять в черновик' }));
  expect(await screen.findByText('Принято в черновик')).toBeVisible();
  expect(screen.getByText('№8')).toBeVisible();
  expect(screen.getByRole('region', { name: 'Предмет и решение' })).toHaveTextContent(
    'На основе редакции №7',
  );
  expect(publications).toHaveLength(0);
  expect(decisions).toEqual([
    expect.objectContaining({
      expected_version: 7,
      expected_review_digest: proposalFixture.review_digest,
      reason: null,
    }),
  ]);
  expect(await screen.findByRole('button', { name: 'Опубликовать черновик №8' })).toBeDisabled();
  expect(screen.getByText(`Текущий Git HEAD: ${oldHead}`)).not.toBeVisible();
  await userEvent.click(screen.getByText('Основание публикации'));
  expect(screen.getByText(`Текущий Git HEAD: ${oldHead}`)).toBeVisible();
  await publish();
  expect(await screen.findByText('Черновик №8 опубликован.')).toBeVisible();
  expect(screen.getByText(`Git commit: ${newHead}`)).not.toBeVisible();
  expect(publications).toEqual([
    expect.objectContaining({
      draft_version: 8,
      expected_head: oldHead,
      reason: 'Опубликовать назначение ответственности',
    }),
  ]);
});

it.each([
  {
    changed: { ...status, draft_version: 9 },
    message: 'Принятый черновик №8 больше не является текущим',
  },
  {
    changed: { ...status, observed_head: 'e'.repeat(40) },
    message: 'Git HEAD не совпадает с записанной редакцией задачи',
  },
])('blocks publication when $message', async ({ changed, message }) => {
  server.use(http.get('/api/tasks/:task/architecture', () => HttpResponse.json(changed)));
  show();
  expect(await screen.findByText(message, { exact: false })).toBeVisible();
  await userEvent.type(screen.getByRole('textbox', { name: 'Причина публикации' }), 'Причина');
  expect(screen.getByRole('button', { name: 'Опубликовать черновик №8' })).toBeDisabled();
});

it('rechecks the displayed head before publishing and preserves the reason when it moved', async () => {
  let reads = 0;
  let publications = 0;
  server.use(
    http.get('/api/tasks/:task/architecture', () =>
      HttpResponse.json(
        ++reads === 1
          ? status
          : {
              ...status,
              observed_head: newHead,
              binding: { ...status.binding, head_sha: newHead },
            },
      ),
    ),
    http.post('/api/tasks/:task/architecture/publications', () => {
      publications++;
      return HttpResponse.json({});
    }),
  );
  show();
  await publish('Сохранить эту причину');
  expect(await screen.findByRole('alert')).toHaveTextContent('Git HEAD изменился после просмотра');
  expect(screen.getByRole('textbox', { name: 'Причина публикации' })).toHaveValue(
    'Сохранить эту причину',
  );
  expect(publications).toBe(0);
});

it('recovers a committed publication by operation ID after its response was lost and the card reopened', async () => {
  let commandId = '';
  let publications = 0;
  let available = false;
  server.use(
    http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
      commandId = zPublishDraft.parse(await request.json()).operation_id;
      publications++;
      return HttpResponse.error();
    }),
    http.get('/api/tasks/:task/architecture/operations/:operation', ({ params }) =>
      available
        ? HttpResponse.json(operation(String(params['operation'])))
        : HttpResponse.json({ code: 'database_unavailable' }, { status: 503 }),
    ),
  );
  const first = show();
  await publish();
  await screen.findByRole('button', { name: 'Проверить / повторить публикацию' });
  first.unmount();
  available = true;
  serverStatus = publishedStatus;
  show();
  expect(await screen.findByText('Черновик №8 опубликован.')).toBeVisible();
  expect(screen.getByText(`Git commit: ${newHead}`)).not.toBeVisible();
  expect(publications).toBe(1);
  expect(commandId).toMatch(/^[0-9a-f-]{36}$/);
});

it('replays the original publication command after reload even when a newer draft became current', async () => {
  const commands: unknown[] = [];
  server.use(
    http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
      const command = zPublishDraft.parse(await request.json());
      commands.push(command);
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json({
            ...operation(command.operation_id),
            outcome: 'conflict',
            result: null,
            error: {
              operation_id: command.operation_id,
              status_code: 409,
              code: 'draft_version_conflict',
              message: 'Draft changed',
              issues: [],
            },
          });
    }),
    http.get('/api/tasks/:task/architecture/operations/:operation', () =>
      HttpResponse.json({ code: 'not_found' }, { status: 404 }),
    ),
  );
  const first = show();
  await publish('Исходная причина');
  await screen.findByRole('button', { name: 'Проверить / повторить публикацию' });
  first.unmount();
  server.use(
    http.get('/api/tasks/:task/architecture', () =>
      HttpResponse.json({ ...status, draft_version: 9 }),
    ),
  );
  show();
  const retry = await screen.findByRole('button', { name: 'Проверить / повторить публикацию' });
  await waitFor(() => expect(retry).toBeEnabled());
  await userEvent.click(retry);
  expect(await screen.findByText(/Версия черновика изменилась/)).toBeVisible();
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  expect(commands[1]).toEqual(
    expect.objectContaining({
      draft_version: 8,
      expected_head: oldHead,
      reason: 'Исходная причина',
    }),
  );
});

it('polls an unfinished publication to its durable receipt without posting twice', async () => {
  let publications = 0;
  let reads = 0;
  server.use(
    http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
      publications++;
      const command = zPublishDraft.parse(await request.json());
      return HttpResponse.json(operation(command.operation_id, false), { status: 202 });
    }),
    http.get('/api/tasks/:task/architecture/operations/:operation', ({ params }) => {
      reads++;
      if (reads > 1) serverStatus = publishedStatus;
      return HttpResponse.json(operation(String(params['operation']), reads > 1));
    }),
  );
  show();
  await publish();
  expect(await screen.findByText('Публикация ещё выполняется.')).toBeVisible();
  expect(await screen.findByText('Черновик №8 опубликован.', {}, { timeout: 4000 })).toBeVisible();
  expect(screen.getByText(`Git commit: ${newHead}`)).not.toBeVisible();
  expect(publications).toBe(1);
});

it('opens the accepted diagram with the saved version, digest and view instead of the latest draft', async () => {
  const sources: unknown[] = [];
  const diagrams: unknown[] = [];
  server.use(
    http.post('/api/tasks/:task/diagram-views', async ({ request }) => {
      sources.push(await request.json());
      return HttpResponse.json({
        views: [{ id: accepted.view_id, name: 'Компоненты отчётности' }],
      });
    }),
    http.post('/api/tasks/:task/chats/:chat/diagrams', async ({ request }) => {
      const command: unknown = await request.json();
      diagrams.push(command);
      return HttpResponse.json({
        message_id: fixtureId('diagram'),
        task_id: taskId,
        source: { kind: 'draft', version: 8, digest: accepted.accepted_digest },
        revision_label: 'Черновик №8',
        model_digest: accepted.accepted_digest,
        svg_digest: 'a'.repeat(64),
        projection: {
          view_id: accepted.view_id,
          view_name: 'Компоненты отчётности',
          profile: 'light-v1',
          puml: '@startuml\n@enduml',
          nodes: [],
          edges: [],
        },
      });
    }),
  );
  show();
  await userEvent.click(screen.getByRole('button', { name: 'Показать принятую схему' }));
  await screen.findByRole('option', { name: 'Компоненты отчётности' });
  await userEvent.click(screen.getByRole('button', { name: 'Добавить в историю чата' }));
  await screen.findByText('Схема сохранена в истории чата.');
  expect(sources).toEqual([{ kind: 'draft', version: 8, digest: accepted.accepted_digest }]);
  expect(diagrams).toEqual([
    expect.objectContaining({
      source: { kind: 'draft', version: 8, digest: accepted.accepted_digest },
      view_id: accepted.view_id,
    }),
  ]);
});

it('does not offer publication when the server refuses a stale acceptance', async () => {
  server.use(
    http.post('/api/tasks/:task/proposals/:proposal/accept', () =>
      HttpResponse.json({ code: 'git_head_conflict' }, { status: 409 }),
    ),
  );
  show(<ProposalCard taskId={taskId} messageId={proposalFixture.proposal_id} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Принять в черновик' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Git HEAD задачи изменился');
  expect(
    screen.queryByRole('button', { name: 'Опубликовать черновик №8' }),
  ).not.toBeInTheDocument();
  expect(screen.getByText(proposalFixture.alternative!)).not.toBeVisible();
  await userEvent.click(screen.getByText('Аргументы и альтернатива'));
  expect(screen.getByText(proposalFixture.alternative!)).toBeVisible();
});

it('explains publication permission failure while keeping the reason editable', async () => {
  server.use(
    http.post('/api/tasks/:task/architecture/publications', () =>
      HttpResponse.json({ code: 'permission_denied' }, { status: 403 }),
    ),
  );
  show();
  await publish('Моя сохранённая причина');
  expect(await screen.findByRole('alert')).toHaveTextContent('Нет права публиковать архитектуру');
  expect(screen.getByRole('textbox', { name: 'Причина публикации' })).toHaveValue(
    'Моя сохранённая причина',
  );
  expect(screen.getByRole('textbox', { name: 'Причина публикации' })).toBeEnabled();
  expect(
    screen.queryByRole('button', { name: 'Проверить / повторить публикацию' }),
  ).not.toBeInTheDocument();
});

it.each([
  { override: { draft_version: 9 }, message: 'Редакция квитанции не совпадает' },
  {
    override: { operation_id: fixtureId('wrong-publication') },
    message: 'Квитанция относится к другой операции',
  },
])(
  'requires recovery for a receipt with wrong identity: $message',
  async ({ override, message }) => {
    server.use(
      http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
        const command = zPublishDraft.parse(await request.json());
        return HttpResponse.json({ ...receipt(command.operation_id), ...override });
      }),
      http.get('/api/tasks/:task/architecture/operations/:operation', () =>
        HttpResponse.json({ code: 'not_found' }, { status: 404 }),
      ),
    );
    show();
    await publish();
    expect(await screen.findByRole('alert')).toHaveTextContent(message);
    expect(screen.queryByText(`Git commit: ${newHead}`)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Проверить / повторить публикацию' })).toBeVisible();
  },
);

it('publishes the verified accepted input when the published snapshot has its own digest', async () => {
  show();
  await publish();
  expect(await screen.findByText('Черновик №8 опубликован.')).toBeVisible();
  expect(screen.getByText(`Git commit: ${newHead}`)).not.toBeVisible();
  expect(
    screen.getByText(/снимок дополнен результатами проверки источников и структуры/),
  ).toBeVisible();
  await userEvent.click(screen.getByText('Технические сведения публикации'));
  expect(screen.getByText(`Git commit: ${newHead}`)).toBeVisible();
  expect(screen.getByText(`Digest принятого черновика: ${selectedDigest}`)).toBeVisible();
  expect(screen.getByText(`Digest опубликованного снимка: ${publishedDigest}`)).toBeVisible();
});

it('blocks publication before POST when selected canonical bytes do not match the accepted digest', async () => {
  let posts = 0;
  server.use(
    http.get('/api/tasks/:task/architecture-draft/revisions/8', () =>
      HttpResponse.json({
        task_id: taskId,
        version: 8,
        canonical_json: '{"id":"подменённый-черновик","version":8}\n',
      }),
    ),
    http.post('/api/tasks/:task/architecture/publications', () => {
      posts++;
      return HttpResponse.json({});
    }),
  );
  show();
  await publish('Проверить точный принятый снимок');
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Digest принятого черновика не совпадает',
  );
  expect(posts).toBe(0);
  expect(screen.queryByText(`Git commit: ${newHead}`)).not.toBeInTheDocument();
  expect(screen.getByRole('textbox', { name: 'Причина публикации' })).toHaveValue(
    'Проверить точный принятый снимок',
  );
});

it('preserves the published revision shortcut after a newer draft and head appear', async () => {
  const sources: unknown[] = [];
  const first = show();
  await publish();
  await screen.findByText('Черновик №8 опубликован.');
  first.unmount();
  server.use(
    http.get('/api/tasks/:task/architecture', () =>
      HttpResponse.json({
        ...status,
        draft_version: 9,
        published_draft_version: 9,
        published_head: 'f'.repeat(40),
        observed_head: 'f'.repeat(40),
        binding: { ...status.binding, head_sha: 'f'.repeat(40) },
      }),
    ),
    http.post('/api/tasks/:task/diagram-views', async ({ request }) => {
      sources.push(await request.json());
      return HttpResponse.json({
        views: [{ id: accepted.view_id, name: 'Компоненты отчётности' }],
      });
    }),
  );
  show();
  expect(await screen.findByText(/Требуется сверка публикации с Git/)).toBeVisible();
  expect(screen.queryByText('Черновик №8 опубликован.')).not.toBeInTheDocument();
  expect(screen.getByText(`Git commit: ${newHead}`)).not.toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Показать опубликованную схему' }));
  await waitFor(() => expect(sources).toEqual([{ kind: 'git', sha: newHead }]));
});

it('waits for a terminal outcome even if an unfinished operation includes a planned result', async () => {
  server.use(
    http.post('/api/tasks/:task/architecture/publications', async ({ request }) => {
      const command = zPublishDraft.parse(await request.json());
      return HttpResponse.json(
        {
          ...operation(command.operation_id, false),
          result: receipt(command.operation_id),
          recovery_status: 'reconciliation_required',
        },
        { status: 202 },
      );
    }),
    http.get('/api/tasks/:task/architecture/operations/:operation', ({ params }) =>
      HttpResponse.json({
        ...operation(String(params['operation']), false),
        result: receipt(String(params['operation'])),
        recovery_status: 'reconciliation_required',
      }),
    ),
  );
  show();
  await publish();
  expect(
    await screen.findByText('Для завершения публикации требуется сверка состояния Git.'),
  ).toBeVisible();
  expect(screen.queryByText(`Git commit: ${newHead}`)).not.toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: 'Показать опубликованную схему' }),
  ).not.toBeInTheDocument();
});

it.each([
  ['applicability_review_stale', 'Подтверждение применимости устарело'],
  ['applicability_review_untrusted', 'Проверка применимости в JSON не заменяет серверное принятие'],
])('explains why %s prevents publication', async (code, message) => {
  server.use(
    http.post('/api/tasks/:task/architecture/publications', () =>
      HttpResponse.json({ code }, { status: 409 }),
    ),
  );
  show();
  await publish();
  expect(await screen.findByRole('alert')).toHaveTextContent(message);
  expect(screen.queryByText(`Git commit: ${newHead}`)).not.toBeInTheDocument();
});

it.each([
  { observed: null, source: 'server' },
  { observed: oldHead, source: 'cached' },
  { observed: newHead, source: 'reconciliation' },
])(
  'keeps the receipt but withholds publication success for $source without verified Git state',
  async ({ observed, source }) => {
    const id = fixtureId('unverified');
    if (source !== 'server') {
      const snapshot =
        source === 'cached'
          ? receipt(id)
          : { ...operation(id), recovery_status: 'reconciliation_required' };
      sessionStore.set(
        `proposal-publication:${taskId}:${accepted.proposal_id}:outcome`,
        JSON.stringify(snapshot),
      );
    }
    server.use(
      http.get('/api/tasks/:task/architecture', () =>
        HttpResponse.json({
          ...status,
          published_draft_version: 8,
          published_head: newHead,
          observed_head: observed,
          binding: { ...status.binding, head_sha: newHead },
        }),
      ),
    );
    show();
    expect(await screen.findByText(/Требуется сверка публикации с Git/)).toBeVisible();
    expect(screen.getByText('Черновик №8 сохранён.')).toBeVisible();
    expect(screen.queryByText('Черновик №8 опубликован.')).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'Опубликовать черновик №8' }),
    ).not.toBeInTheDocument();
    await userEvent.click(screen.getByText('Технические сведения публикации'));
    expect(screen.getByText(`Git commit: ${newHead}`)).toBeVisible();
  },
);

it('retains publication identity when a receipt check fails with a client error', async () => {
  let writes = 0;
  server.use(
    http.post('/api/tasks/:task/architecture/publications', () => {
      writes++;
      return HttpResponse.error();
    }),
    http.get('/api/tasks/:task/architecture/operations/:operation', () =>
      HttpResponse.json({ code: 'access_denied' }, { status: 403 }),
    ),
  );
  show();
  await publish();
  const retry = await screen.findByRole('button', { name: 'Проверить / повторить публикацию' });
  await waitFor(() => expect(retry).toBeEnabled());
  await userEvent.click(retry);
  expect(await screen.findByText(/Не удалось сверить квитанцию публикации/)).toBeVisible();
  expect(screen.getByText(/Исход публикации в Git проверяется/)).toBeVisible();
  expect(screen.getByRole('button', { name: 'Опубликовать черновик №8' })).toBeDisabled();
  expect(writes).toBe(1);
});
