import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { zConfirmApplicability } from '../../../shared/api/generated/zod.gen';
import { proposalFixture } from '../../../shared/api/resources/proposal-test-fixtures';
import type { ApplicabilityView } from '../../../shared/api/resources/proposals';
import { fixtureHash, fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../../shared/storage/session-storage';
import { ProposalApplicability } from './proposal-applicability';

const review: ApplicabilityView = {
  proposal_id: proposalFixture.proposal_id,
  base_version: proposalFixture.base_version,
  snapshot_digest: fixtureHash('catalogue'),
  review_digest: fixtureHash('review'),
  requirement: 'Sales ingestion',
  target: 'Loader',
  rationale: 'Reuse the existing supported loader.',
  can_review: true,
  actor_name: null,
  decided_at: null,
  rows: [
    {
      kind: 'requirement',
      id: fixtureId('payroll'),
      revision: 3,
      title: 'Payroll retention',
      text: 'Payroll records must remain for seven years.',
      sources: [
        {
          id: fixtureId('payroll-source'),
          quote: 'Payroll records must remain for seven years.',
          locator: 'HR § 8',
          view_url: null,
        },
      ],
      support_problem: 'No rationale citation for this condition.',
      choice: {
        kind: 'requirement',
        id: fixtureId('payroll'),
        revision: 3,
        applicability: 'unresolved',
        reason: '',
        semantic_reviewed: false,
      },
    },
  ],
};
const server = setupServer(
  http.get('/api/tasks/:task/proposals/:id/applicability', () => HttpResponse.json(review)),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});
afterAll(() => server.close());

function show() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ProposalApplicability
        taskId="task"
        proposal={{
          ...proposalFixture,
          applicability_review_available: true,
          status: 'needs_input',
        }}
      />
    </QueryClientProvider>,
  );
}

it('requires an explicit row decision, reason and complete catalogue confirmation', async () => {
  const commands: unknown[] = [];
  server.use(
    http.post('/api/tasks/:task/proposals/:id/applicability', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json(proposalFixture);
    }),
  );
  show();
  await userEvent.click(screen.getByRole('button', { name: 'Проверить применимость ограничений' }));
  expect(await screen.findByText('Назначение компонента: Loader')).toBeVisible();
  expect(screen.getByRole('link', { name: 'HR § 8' })).toHaveAttribute(
    'href',
    `/api/tasks/task/architecture-draft/revisions/${String(review.base_version)}/sources/${fixtureId('payroll-source')}/parsed`,
  );
  const row = screen.getByRole('group', { name: 'Payroll retention · редакция №3' });
  const save = screen.getByRole('button', { name: 'Сохранить решение о применимости' });
  expect(save).toBeDisabled();
  await userEvent.selectOptions(
    within(row).getByRole('combobox', { name: 'Область условия' }),
    'not_applicable',
  );
  await userEvent.type(
    within(row).getByRole('textbox', { name: 'Причина решения об области' }),
    'The assignment does not affect payroll.',
  );
  expect(save).toBeDisabled();
  await userEvent.click(
    screen.getByRole('checkbox', {
      name: 'Я рассмотрел весь показанный каталог для этого назначения',
    }),
  );
  await userEvent.click(save);
  expect(await screen.findByText(/Предложение готово к отдельному принятию/)).toBeVisible();
  expect(commands).toHaveLength(1);
  const command = zConfirmApplicability.parse(commands[0]);
  expect(command).toMatchObject({
    expected_version: review.base_version,
    snapshot_digest: fixtureHash('catalogue'),
    expected_review_digest: fixtureHash('review'),
    confirm_catalogue: true,
    choices: [
      {
        kind: 'requirement',
        id: fixtureId('payroll'),
        revision: 3,
        applicability: 'not_applicable',
        reason: 'The assignment does not affect payroll.',
        semantic_reviewed: false,
      },
    ],
  });
});

it('keeps semantic judgment separate from selecting applicable', async () => {
  show();
  await userEvent.click(screen.getByRole('button', { name: 'Проверить применимость ограничений' }));
  const scope = await screen.findByRole('combobox', { name: 'Область условия' });
  await userEvent.selectOptions(scope, 'applicable');
  expect(
    screen.getByRole('checkbox', {
      name: 'Я проверил достаточность обоснования для этого условия',
    }),
  ).not.toBeChecked();
  expect(screen.getByText(/Если условие применимо: No rationale citation/)).toBeVisible();
  await userEvent.selectOptions(scope, 'unresolved');
  expect(
    screen.queryByRole('checkbox', {
      name: 'Я проверил достаточность обоснования для этого условия',
    }),
  ).not.toBeInTheDocument();
});

it('does not present a partial or previously cached form after source access fails', async () => {
  server.use(
    http.get('/api/tasks/:task/proposals/:id/applicability', () =>
      HttpResponse.json(
        { code: 'permission_denied', message: 'Source access denied' },
        { status: 403 },
      ),
    ),
  );
  show();
  await userEvent.click(screen.getByRole('button', { name: 'Проверить применимость ограничений' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Нет права');
  expect(screen.queryByRole('combobox', { name: 'Область условия' })).not.toBeInTheDocument();
  expect(screen.queryByText('Payroll retention')).not.toBeInTheDocument();
});

it.each([false, true])(
  'resets edits and confirmation when refetch returns a new saved review (equal choices: %s)',
  async (equalChoices) => {
    let newer = false;
    const commands: unknown[] = [];
    const latest: ApplicabilityView = {
      ...review,
      review_digest: fixtureHash('architect-b-review'),
      actor_name: 'Architect B',
      decided_at: '2026-12-03T18:00:00Z',
      rows: review.rows.map((row) => ({
        ...row,
        choice: {
          ...row.choice,
          reason: equalChoices ? '' : 'Architect B still needs the scope resolved.',
        },
      })),
    };
    server.use(
      http.get('/api/tasks/:task/proposals/:id/applicability', () =>
        HttpResponse.json(newer ? latest : review),
      ),
      http.post('/api/tasks/:task/proposals/:id/applicability', async ({ request }) => {
        commands.push(await request.json());
        return HttpResponse.json(proposalFixture);
      }),
    );
    show();
    const refresh = screen.getByRole('button', { name: 'Проверить применимость ограничений' });
    await userEvent.click(refresh);
    const scope = await screen.findByRole('combobox', { name: 'Область условия' });
    await userEvent.selectOptions(scope, 'not_applicable');
    await userEvent.type(
      screen.getByRole('textbox', { name: 'Причина решения об области' }),
      'Unsaved architect A draft.',
    );
    await userEvent.click(
      screen.getByRole('checkbox', {
        name: 'Я рассмотрел весь показанный каталог для этого назначения',
      }),
    );
    expect(screen.getByRole('button', { name: 'Сохранить решение о применимости' })).toBeEnabled();
    newer = true;
    await userEvent.click(refresh);
    expect(await screen.findByText(/Область подтвердил: Architect B/)).toBeVisible();
    expect(screen.getByRole('combobox', { name: 'Область условия' })).toHaveValue('unresolved');
    expect(screen.getByRole('textbox', { name: 'Причина решения об области' })).toHaveValue(
      latest.rows[0]?.choice.reason,
    );
    expect(
      screen.getByRole('checkbox', {
        name: 'Я рассмотрел весь показанный каталог для этого назначения',
      }),
    ).not.toBeChecked();
    expect(screen.getByRole('button', { name: 'Сохранить решение о применимости' })).toBeDisabled();
    expect(commands).toEqual([]);
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Область условия' }),
      'not_applicable',
    );
    await userEvent.clear(screen.getByRole('textbox', { name: 'Причина решения об области' }));
    await userEvent.type(
      screen.getByRole('textbox', { name: 'Причина решения об области' }),
      'Fresh deliberate scope decision.',
    );
    await userEvent.click(
      screen.getByRole('checkbox', {
        name: 'Я рассмотрел весь показанный каталог для этого назначения',
      }),
    );
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить решение о применимости' }));
    expect(await screen.findByText(/Предложение готово к отдельному принятию/)).toBeVisible();
    expect(commands).toHaveLength(1);
    expect(zConfirmApplicability.parse(commands[0])).toMatchObject({
      expected_review_digest: fixtureHash('architect-b-review'),
      snapshot_digest: review.snapshot_digest,
      choices: [
        {
          ...review.rows[0]?.choice,
          applicability: 'not_applicable',
          reason: 'Fresh deliberate scope decision.',
        },
      ],
    });
  },
);
