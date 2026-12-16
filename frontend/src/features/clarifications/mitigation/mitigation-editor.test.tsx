import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import {
  mitigationCommandSchema,
  type MitigationCommand,
  type MitigationReview,
  type MitigationEvent,
} from '../../../shared/api/resources/mitigation-reviews';
import { sessionStore } from '../../../shared/storage/session-storage';
import { MitigationEditor } from './mitigation-editor';

const current: MitigationReview['current'] = {
  decision: {
    decision_id: fixtureId('assumption'),
    kind: 'assumption',
    question_id: fixtureId('question'),
    run_id: fixtureId('run'),
    question_revision: 1,
    operation_id: fixtureId('operation'),
    created_at: '2026-12-16T00:00:00Z',
    author_id: fixtureId('author'),
    author: 'Анна',
    risk_id: fixtureId('risk'),
    resolution: 'pending',
    revision: 3,
    basis: 'Инвентаризация',
    text: 'Применяем локальный каталог',
    assumption: {
      responsible: 'ИТ',
      verification_condition: 'Тест',
      consequences: 'Отказ во входе',
      mitigation: 'Проверка доступа',
    },
    requirement_ids: [fixtureId('requirement')],
    source_versions: [],
    resolution_reason: null,
    resolved_author: null,
    resolved_at: null,
    resolved_by: null,
    previous_revisions: [],
  },
  risk: {
    id: fixtureId('risk'),
    decision_id: fixtureId('assumption'),
    revision: 5,
    consequences: 'Отказ во входе',
    mitigation: 'Проверка доступа',
    status: 'open',
    resolution_reason: null,
  },
};
const proposal: MitigationEvent = {
  operation_id: fixtureId('propose'),
  version: 1,
  created_at: '2026-12-16T09:00:00Z',
  author_id: fixtureId('editor'),
  author: 'Иван',
  action: 'propose',
  reason: null,
  result: null,
  proposal: {
    before: current,
    proposal_id: fixtureId('first'),
    content: { mitigation: 'Аудит прав', rationale: 'Смена ролей', scope: 'Пилот' },
  },
};
const endpoint = `/api/risks/${current.risk.id}/mitigation-review`;
const initial: MitigationReview = { current, events: [], stale: false, available: true };
let state = initial;
const commands: MitigationCommand[] = [];
const server = setupServer(http.get(endpoint, () => HttpResponse.json(state)));
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  commands.length = 0;
  sessionStore.clear();
  state = initial;
});

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={client}>
      <MitigationEditor basis={current} />
    </QueryClientProvider>,
  );
  return { ...view, client };
}

async function openProposal() {
  state = { ...initial, events: [proposal] };
  const view = show();
  await userEvent.click(screen.getByRole('button', { name: 'Изменить меры снижения' }));
  await userEvent.click(await screen.findByRole('button', { name: 'Выбрать текущую редакцию' }));
  return view;
}

it('retains the reviewed versions and all draft fields after conflict and reload', async () => {
  server.use(
    http.post(endpoint, async ({ request }) => {
      commands.push(mitigationCommandSchema.parse(await request.json()));
      state = {
        ...initial,
        current: { ...current, risk: { ...current.risk, revision: 6, mitigation: 'Новые меры' } },
      };
      return HttpResponse.json({ code: 'stale_mitigation_basis' }, { status: 409 });
    }),
  );
  const view = show();
  await userEvent.click(screen.getByRole('button', { name: 'Изменить меры снижения' }));
  await userEvent.type(await screen.findByLabelText('Новые меры снижения'), ' еженедельно');
  await userEvent.type(screen.getByLabelText('Обоснование мер'), 'Ротация');
  await userEvent.type(screen.getByLabelText('Область применения мер'), 'ИТ');
  await userEvent.click(screen.getByRole('button', { name: 'Предложить меры' }));
  expect(await screen.findByText('Черновик · Проверка доступа еженедельно')).toBeVisible();
  expect(commands).toEqual([
    {
      operation_id: commands[0]?.operation_id,
      action: 'propose',
      decision_id: fixtureId('assumption'),
      expected_version: 0,
      expected_decision_revision: 3,
      expected_risk_revision: 5,
      content: { mitigation: 'Проверка доступа еженедельно', rationale: 'Ротация', scope: 'ИТ' },
    },
  ]);
  view.unmount();
  show();
  expect(await screen.findByText('Черновик · Проверка доступа еженедельно')).toBeVisible();
  expect(screen.getByText('Ротация')).toBeVisible();
  expect(screen.getByText('ИТ')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Предложить меры' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Выбрать текущую редакцию' }));
  expect(screen.getByLabelText('Новые меры снижения')).toHaveValue('Новые меры');
});

it('never silently retargets edits or rejection reasons to a competing revision', async () => {
  const view = await openProposal();
  await userEvent.type(screen.getByLabelText('Новые меры снижения'), ' каждый день');
  expect(screen.getByRole('button', { name: 'Подтвердить меры снижения' })).toBeDisabled();
  await userEvent.type(screen.getByLabelText('Причина отказа от мер'), 'Частый аудит');
  state = {
    ...initial,
    events: [
      proposal,
      {
        ...proposal,
        action: 'refine',
        version: 2,
        operation_id: fixtureId('other'),
        proposal: { ...proposal.proposal, proposal_id: fixtureId('second') },
      },
    ],
  };
  await view.client.invalidateQueries();
  expect(await screen.findByText('Черновик · Аудит прав каждый день')).toBeVisible();
  expect(screen.queryByText(/Ваша операция/)).not.toBeInTheDocument();
  view.unmount();
  show();
  expect(await screen.findByText('Частый аудит')).toBeVisible();
  expect(
    screen.queryByRole('button', { name: 'Подтвердить меры снижения' }),
  ).not.toBeInTheDocument();
});

it('recovers its committed confirmation after response loss by operation identity', async () => {
  server.use(
    http.post(endpoint, async ({ request }) => {
      const command = mitigationCommandSchema.parse(await request.json());
      commands.push(command);
      const risk = { ...current.risk, revision: 6, mitigation: 'Аудит прав' };
      state = {
        ...state,
        current: { ...current, risk },
        events: [
          proposal,
          {
            ...proposal,
            operation_id: command.operation_id,
            action: 'confirm',
            version: 2,
            result: risk,
          },
        ],
      };
      return HttpResponse.error();
    }),
  );
  const view = await openProposal();
  await userEvent.click(screen.getByRole('button', { name: 'Подтвердить меры снижения' }));
  await waitFor(() => expect(commands).toHaveLength(1));
  view.unmount();
  show();
  expect(await screen.findByText('Ваша операция сохранена · редакция 2')).toBeVisible();
  expect(screen.getByText('Действующие меры · Аудит прав')).toBeVisible();
  expect(commands).toEqual([
    {
      operation_id: commands[0]?.operation_id,
      action: 'confirm',
      proposal_id: fixtureId('first'),
      decision_id: fixtureId('assumption'),
      expected_version: 1,
      expected_decision_revision: 3,
      expected_risk_revision: 5,
    },
  ]);
});
