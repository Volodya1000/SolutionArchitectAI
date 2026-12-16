import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import type {
  RefinementCommand,
  RefinementEvent,
  RefinementReview,
} from '../../../shared/api/resources/requirement-refinements';
import { refinementCommandSchema } from '../../../shared/api/resources/requirement-refinements';
import { scopeKey } from '../../../shared/api/scope/task-address';
import { sessionStore } from '../../../shared/storage/session-storage';
import { RequirementRefinementReview } from './requirement-refinement';

const basis: RefinementReview['basis'] = {
  analysis: {
    run_id: fixtureId('run'),
    history_id: fixtureId('history'),
    cycle: 0,
    initialized: true,
    resume_pending: false,
    resume_version: 0,
    metadata: null,
    questions: [],
    decisions: [],
    risks: [],
    requirements: [],
    completed_cycles: [],
    conflict_assessments: [],
  },
  requirement_id: fixtureId('requirement'),
  previous_id: null,
  previous_text: 'Original retention rule',
  sources: [],
  sources_current: true,
};
const proposal: RefinementEvent = {
  operation_id: fixtureId('prepare'),
  author_id: fixtureId('author'),
  author: 'Архитектор',
  created_at: '2026-12-16T00:00:00Z',
  version: 1,
  proposal_id: fixtureId('proposal'),
  status: 'proposed',
  origin: 'model',
  model_name: 'test',
  basis,
  message_ids: [fixtureId('reply')],
  content: {
    text: 'Pilot retention rule',
    reason: 'Pilot capacity',
    scope: 'Pilot only',
    conditions: 'Unchanged schedule',
    divergence: 'Retention changes',
    open_remainder: 'Backups undecided',
  },
  reason: null,
  receipt: null,
};
let state: RefinementReview;
const commands: RefinementCommand[] = [];
const endpoint = `/api/chats/${fixtureId('chat')}/requirement-refinement`;
const server = setupServer(
  http.get(endpoint, () => HttpResponse.json(state)),
  http.post(endpoint, async ({ request }) => {
    commands.push(refinementCommandSchema.parse(await request.json()));
    return HttpResponse.json({ code: 'refinement_review_changed' }, { status: 409 });
  }),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  commands.length = 0;
  sessionStore.clear();
});
function show(current = true, snapshot?: RefinementReview) {
  state = snapshot ?? {
    version: 1,
    current,
    basis,
    events: [proposal],
    history: [proposal],
    last_message_id: fixtureId('reply'),
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <RequirementRefinementReview chatId={fixtureId('chat')} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, client };
}
it('shows original and exact proposed wording, scope, divergence and unresolved work', async () => {
  show();
  expect(
    within(
      await screen.findByRole('article', { name: 'Предложение редакции требования' }),
    ).getByText('Pilot retention rule'),
  ).toBeVisible();
  expect(screen.getByText('До: Original retention rule')).toBeVisible();
  expect(screen.getByText('Backups undecided')).toBeVisible();
  expect(screen.getByText('Retention changes')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Согласовать редакцию требования' })).toBeEnabled();
  expect(screen.queryByRole('button', { name: 'Сохранить дополнение' })).not.toBeInTheDocument();
});
it('sends only proposal identity for the first confirmation', async () => {
  show();
  await userEvent.click(
    await screen.findByRole('button', { name: 'Согласовать редакцию требования' }),
  );
  await screen.findByRole('alert');
  expect(commands).toHaveLength(1);
  expect(commands[0]).toMatchObject({
    action: 'accept',
    expected_version: 1,
    proposal_id: proposal.proposal_id,
  });
  expect(commands[0]?.operation_id).toMatch(/^[a-f0-9-]{36}$/);
});
it('prevents acceptance of stale bases while keeping the proposal readable', async () => {
  show(false);
  expect(
    await screen.findByRole('button', { name: 'Согласовать редакцию требования' }),
  ).toBeDisabled();
  expect(
    within(screen.getByRole('article', { name: 'Предложение редакции требования' })).getByText(
      'Pilot retention rule',
    ),
  ).toBeVisible();
  expect(screen.getByText(/Основание или обсуждение изменилось/)).toBeVisible();
});
it('requires a rejection reason and does not send an approval', async () => {
  show();
  const reject = await screen.findByRole('button', { name: 'Отказаться с причиной' });
  expect(reject).toBeDisabled();
  await userEvent.type(screen.getByLabelText('Причина отказа'), 'Uncovered exception');
  await userEvent.click(reject);
  await screen.findByRole('alert');
  expect(commands[0]).toMatchObject({
    action: 'reject',
    reason: 'Uncovered exception',
    proposal_id: proposal.proposal_id,
  });
});
it('edits a separate proposal before it can be approved', async () => {
  show();
  await userEvent.click(await screen.findByRole('button', { name: 'Уточнить предложение' }));
  await userEvent.clear(screen.getByLabelText('Предлагаемая формулировка со всеми условиями'));
  await userEvent.type(
    screen.getByLabelText('Предлагаемая формулировка со всеми условиями'),
    'Corrected pilot wording',
  );
  expect(
    screen.queryByRole('button', { name: 'Согласовать редакцию требования' }),
  ).not.toBeInTheDocument();
  await userEvent.click(
    screen.getByRole('button', { name: 'Сохранить новый вариант для рассмотрения' }),
  );
  await screen.findByRole('alert');
  expect(commands[0]).toMatchObject({
    action: 'refine',
    content: { ...proposal.content, text: 'Corrected pilot wording' },
  });
});

it('retries the exact persisted command after reload when no receipt exists', async () => {
  const pending: RefinementCommand = {
    action: 'refine',
    operation_id: fixtureId('pending-refine'),
    expected_version: 1,
    proposal_id: proposal.proposal_id,
    content: { ...proposal.content, text: 'Exact reviewed local command' },
  };
  sessionStore.set(
    `${scopeKey.join(':')}:clarifications:requirement-refinement:${fixtureId('chat')}`,
    JSON.stringify(pending),
  );
  show();
  await userEvent.click(
    await screen.findByRole('button', { name: 'Повторить сохранённую команду' }),
  );
  await screen.findByRole('alert');
  expect(commands).toEqual([pending]);
  expect(screen.getByRole('button', { name: 'Согласовать редакцию требования' })).toBeEnabled();
});

it('recovers an already completed command after reload without sending it again', async () => {
  const pending: RefinementCommand = {
    action: 'refine',
    operation_id: fixtureId('completed-refine'),
    expected_version: 0,
    proposal_id: fixtureId('previous-proposal'),
    content: proposal.content,
  };
  sessionStore.set(
    `${scopeKey.join(':')}:clarifications:requirement-refinement:${fixtureId('chat')}`,
    JSON.stringify(pending),
  );
  show(true, {
    version: 1,
    current: true,
    basis,
    events: [{ ...proposal, operation_id: pending.operation_id }],
    history: [],
    last_message_id: fixtureId('reply'),
  });
  expect(
    await screen.findByRole('button', { name: 'Согласовать редакцию требования' }),
  ).toBeEnabled();
  expect(commands).toEqual([]);
  expect(screen.queryByText(/Результат операции уточняется/)).not.toBeInTheDocument();
});

it.each([false, true])(
  'preserves local edits across remote replacement, reload=%s, until explicitly adopted',
  async (reload) => {
    const view = show();
    await userEvent.click(await screen.findByRole('button', { name: 'Уточнить предложение' }));
    const label = 'Предлагаемая формулировка со всеми условиями';
    await userEvent.clear(screen.getByLabelText(label));
    await userEvent.type(screen.getByLabelText(label), 'My independent local wording');
    const remote: RefinementEvent = {
      ...proposal,
      operation_id: fixtureId('remote-operation'),
      proposal_id: fixtureId('remote-proposal'),
      version: 2,
      content: { ...proposal.content, text: 'Remote reviewed wording' },
    };
    state = { ...state, version: 2, events: [proposal, remote], history: [proposal, remote] };
    if (reload) {
      const snapshot = state;
      view.unmount();
      show(true, snapshot);
    } else {
      await view.client.invalidateQueries();
    }
    const adopt = await screen.findByRole('button', { name: 'Перейти к удалённой редакции' });
    expect(screen.getByLabelText(label)).toHaveValue('My independent local wording');
    expect(
      screen.getByRole('button', { name: 'Сохранить новый вариант для рассмотрения' }),
    ).toBeDisabled();
    expect(commands).toEqual([]);
    await userEvent.click(adopt);
    expect(
      within(screen.getByRole('article', { name: 'Предложение редакции требования' })).getByText(
        'Remote reviewed wording',
      ),
    ).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: 'Согласовать редакцию требования' }));
    await screen.findByRole('alert');
    expect(commands).toHaveLength(1);
    expect(commands[0]).toMatchObject({
      action: 'accept',
      expected_version: 2,
      proposal_id: remote.proposal_id,
    });
  },
);

it('persists a submitted command through a lost response and component reload', async () => {
  server.use(
    http.post(endpoint, async ({ request }) => {
      const command = refinementCommandSchema.parse(await request.json());
      commands.push(command);
      if (commands.length === 1) return HttpResponse.error();
      const completed: RefinementEvent = {
        ...proposal,
        operation_id: command.operation_id,
        proposal_id: fixtureId('recovered-proposal'),
        version: 2,
      };
      state = { ...state, version: 2, events: [proposal, completed] };
      return HttpResponse.json(completed);
    }),
  );
  const view = show();
  await userEvent.click(
    await screen.findByRole('button', { name: 'Подготовить новый вариант из обсуждения' }),
  );
  await screen.findByRole('alert');
  expect(commands).toHaveLength(1);
  const first = commands[0];
  view.unmount();
  show();
  await userEvent.click(
    await screen.findByRole('button', { name: 'Повторить сохранённую команду' }),
  );
  await waitFor(() =>
    expect(screen.queryByText(/Результат операции уточняется/)).not.toBeInTheDocument(),
  );
  expect(commands).toEqual([first, first]);
  expect(first).toMatchObject({
    action: 'prepare',
    expected_version: 1,
    last_message_id: fixtureId('reply'),
  });
});

it('retains an edited proposal when another tab accepts it until explicit transition', async () => {
  const view = show();
  await userEvent.click(await screen.findByRole('button', { name: 'Уточнить предложение' }));
  const label = 'Предлагаемая формулировка со всеми условиями';
  await userEvent.clear(screen.getByLabelText(label));
  await userEvent.type(screen.getByLabelText(label), 'Keep my unfinished work');
  const accepted: RefinementEvent = {
    ...proposal,
    operation_id: fixtureId('remote-accept'),
    version: 2,
    status: 'accepted',
  };
  state = { ...state, version: 2, events: [proposal, accepted], history: [proposal, accepted] };
  await view.client.invalidateQueries();
  const adopt = await screen.findByRole('button', { name: 'Перейти к удалённой редакции' });
  expect(screen.getByLabelText(label)).toHaveValue('Keep my unfinished work');
  await userEvent.click(adopt);
  expect(
    screen.queryByRole('article', { name: 'Предложение редакции требования' }),
  ).not.toBeInTheDocument();
  expect(commands).toEqual([]);
});

it('opens the result of a local correction directly, including after reload', async () => {
  server.use(
    http.post(endpoint, async ({ request }) => {
      const command = refinementCommandSchema.parse(await request.json());
      if (command.action !== 'refine') return HttpResponse.error();
      const result: RefinementEvent = {
        ...proposal,
        operation_id: command.operation_id,
        version: 2,
        proposal_id: fixtureId('corrected-proposal'),
        content: command.content,
      };
      state = { ...state, events: [proposal, result], version: 2 };
      return HttpResponse.json(result);
    }),
  );
  const view = show();
  await userEvent.click(await screen.findByRole('button', { name: 'Уточнить предложение' }));
  await userEvent.type(screen.getByLabelText('Принятая область'), ' and testing');
  await userEvent.click(
    screen.getByRole('button', { name: 'Сохранить новый вариант для рассмотрения' }),
  );
  expect(await screen.findByText('Pilot only and testing')).toBeVisible();
  expect(screen.queryByText(/удалённая редакция/)).not.toBeInTheDocument();
  view.unmount();
  show(true, state);
  expect(await screen.findByText('Pilot only and testing')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Согласовать редакцию требования' })).toBeEnabled();
});

it('retains the exact command when its receipt lookup fails before replay', async () => {
  const view = show();
  await screen.findByRole('button', { name: 'Согласовать редакцию требования' });
  server.use(http.get(endpoint, () => HttpResponse.json({}, { status: 409 })));
  await userEvent.click(screen.getByRole('button', { name: 'Согласовать редакцию требования' }));
  expect(
    await screen.findByRole('button', { name: 'Повторить проверку результата' }),
  ).toBeVisible();
  expect(commands).toEqual([]);
  view.unmount();
  server.resetHandlers();
  show();
  await userEvent.click(
    await screen.findByRole('button', { name: 'Повторить сохранённую команду' }),
  );
  await screen.findByRole('alert');
  expect(commands).toEqual([
    expect.objectContaining({
      action: 'accept',
      expected_version: 1,
      proposal_id: proposal.proposal_id,
    }),
  ]);
});
