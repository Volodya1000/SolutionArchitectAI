import { mockRequirementDiscussion } from '../../../shared/api/resources/refinement-test-fixtures';
import { clarificationSchema } from '../../../shared/api/resources/clarifications';
import { pinnedVersionHandlers } from '../../../shared/api/resources/extraction-test-fixtures';
import {
  emptyChecks,
  fixtureHash,
  fixtureId,
} from '../../../shared/api/resources/test-network-fixtures';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupCheckedServer } from '../../../shared/api/transport/http-test-fixtures';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { sessionStore } from '../../../shared/storage/session-storage';
import { Chat } from '../../chat';
import { DiscussionHeader } from '../index';

const source = {
  file_id: fixtureId('file'),
  version_id: fixtureId('v1'),
  sha256: fixtureHash('abc'),
  fragment_id: fixtureId('fragment'),
  locator: { kind: 'lines', start: 2, end: 3, section: 'Срок' },
  quote: 'Исходное требование: хранить отчёты.',
  status: 'verified',
  reason: null,
};
const requirement = {
  id: fixtureId('req'),
  category: 'functional',
  original_text: source.quote,
  normalized_text: 'Хранить отчёты 90 дней по решению архитектора.',
  sources: [source],
  status: 'needs_review',
};
const discussion = {
  chat_id: fixtureId('chat'),
  kind: 'requirement',
  title: 'Обсуждение хранения',
  analysis_id: fixtureId('analysis'),
  requirement_id: fixtureId('req'),
  version_id: null,
  fragment_id: null,
  version_ids: [fixtureId('v1')],
  history_id: fixtureId('history'),
  decision_id: null,
  draft_version: null,
  model_source: null,
  model_subject_id: null,
  model_view_id: null,
  model_design_scope: null,
  backlink: `/requirements?run=${fixtureId('analysis')}&requirement=${fixtureId('req')}`,
};
const clarification = {
  ...{ conflict_assessments: [] },
  metadata: null,
  resume_version: 0,

  run_id: fixtureId('analysis'),
  history_id: fixtureId('history'),
  cycle: 0,
  initialized: true,
  resume_pending: false,
  questions: [],
  decisions: [],
  risks: [],
  requirements: [requirement],
  completed_cycles: [],
};
const server = setupCheckedServer(
  http.get('/api/tasks/:task/architecture-checks/runs', () => HttpResponse.json(emptyChecks)),
  ...pinnedVersionHandlers(),
  http.get('/api/tasks/:task/architecture-draft', () => new HttpResponse(null, { status: 404 })),
  http.get('/api/tasks/:task/diagram-sources', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/chats/:chat/diagrams', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/chats/:chat/proposals', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/chats/:chat/sketches', () => HttpResponse.json([])),
  http.get(`/api/chats/${fixtureId('chat')}/discussion`, () => HttpResponse.json(discussion)),
  ...mockRequirementDiscussion(discussion.chat_id, clarificationSchema.parse(clarification)),
  http.get(`/api/chats/${fixtureId('chat')}`, () =>
    HttpResponse.json({
      chat: {
        id: fixtureId('chat'),
        task_id: fixtureId('task'),
        title: discussion.title,
        created_at: '2026-11-27T00:00:00Z',
      },
      messages: [],
      runs: [],
    }),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});

function show(content = <DiscussionHeader chatId={fixtureId('chat')} />) {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>{content}</MemoryRouter>
    </QueryClientProvider>,
  );
}

it('shows the full effective requirement and original pinned quote even without a question', async () => {
  show();
  const subject = await screen.findByLabelText('Требование обсуждения');
  expect(within(subject).getByText(requirement.normalized_text)).not.toBeVisible();
  await userEvent.click(screen.getByText('Предмет, источники и уточнения'));
  expect(within(subject).getByText(requirement.normalized_text)).toBeVisible();
  const panel = screen.getByRole('complementary', { name: 'Предмет и источники обсуждения' });
  expect(within(panel).getByText(source.quote, { selector: '.readable-content p' })).toBeVisible();
  expect(within(panel).getByRole('link', { name: 'Источник · Строки 2–3' })).toHaveAttribute(
    'href',
    `/documents?version=${fixtureId('v1')}&fragment=${fixtureId('fragment')}&run=${fixtureId('analysis')}`,
  );
  expect(within(panel).queryByText('Блокирующих вопросов: 0')).not.toBeInTheDocument();
  expect(within(panel).getByText(new RegExp(`SHA-256: ${fixtureHash('abc')}`))).not.toBeVisible();
  await userEvent.click(within(panel).getByText('Технические сведения источника'));
  expect(within(panel).getByText(new RegExp(`SHA-256: ${fixtureHash('abc')}`))).toBeVisible();
});

it('shows a pinned architecture discussion with a readable historical backlink and collapsed identity', async () => {
  const source = { kind: 'draft', version: 7, digest: 'a'.repeat(64) };
  const query = new URLSearchParams({
    snapshot: JSON.stringify(source),
    view: fixtureId('data-view'),
    tab: 'matrix',
    relation: fixtureId('reference-flow'),
  });
  const backlink = `/model?${query.toString()}`;
  server.use(
    http.get(`/api/chats/${fixtureId('chat')}/discussion`, () =>
      HttpResponse.json({
        ...discussion,
        kind: 'model_data',
        title: 'Получение справочника',
        analysis_id: null,
        requirement_id: null,
        model_source: source,
        model_subject_id: fixtureId('reference-flow'),
        model_view_id: fixtureId('data-view'),
        model_design_scope: null,
        backlink,
      }),
    ),
  );
  show();
  expect(await screen.findByText('Обсуждение данных и потоков')).toBeVisible();
  expect(screen.getByText('Черновик №7')).toBeVisible();
  expect(
    screen.getByRole('link', { name: 'Вернуться к данным выбранной редакции' }),
  ).toHaveAttribute('href', backlink);
  expect(screen.getByText(`Предмет: ${fixtureId('reference-flow')}`)).not.toBeVisible();
  await userEvent.click(screen.getByText('Технические сведения обсуждения'));
  expect(screen.getByText(`Предмет: ${fixtureId('reference-flow')}`)).toBeVisible();
});

it('preserves the visible conversation and composer draft when the subject panel collapses', async () => {
  const risk = fixtureId('risk');
  server.use(
    ...mockRequirementDiscussion(
      discussion.chat_id,
      clarificationSchema.parse({
        ...clarification,
        risks: [
          {
            id: risk,
            decision_id: fixtureId('decision'),
            consequences: 'Потеря архива',
            mitigation: 'Резервное копирование',
            status: 'open',
            resolution_reason: null,
          },
        ],
      }),
    ),
  );
  show(<Chat chatId={fixtureId('chat')} />);
  expect(await screen.findByRole('link', { name: /Потеря архива/ })).toHaveAttribute(
    'href',
    '/questions?run=' + discussion.analysis_id + '&tab=risks&risk=' + risk,
  );
  expect(screen.getByText('Открытых вопросов · 0')).toBeVisible();
  expect(screen.getByRole('link', { name: 'Все вопросы' })).toHaveAttribute(
    'href',
    '/questions?run=' + discussion.analysis_id + '&questions=all',
  );
  const subject = await screen.findByLabelText('Требование обсуждения');
  await userEvent.click(screen.getByText('Предмет, источники и уточнения'));
  const input = screen.getByRole('textbox', { name: 'Сообщение' });
  await userEvent.type(input, 'Черновик обсуждения');
  expect(
    screen.getByRole('complementary', { name: 'Предмет и источники обсуждения' }),
  ).toBeVisible();
  await userEvent.click(screen.getByText('Предмет, источники и уточнения'));
  expect(within(subject).getByText(requirement.normalized_text)).not.toBeVisible();
  expect(screen.getByText('Обсуждение требования')).toBeVisible();
  expect(screen.getByRole('link', { name: 'Вернуться к требованию' })).toBeVisible();
  expect(input).toHaveValue('Черновик обсуждения');
  expect(input).toBeVisible();
  expect(input).toBeEnabled();
  await userEvent.click(screen.getByText('Предмет, источники и уточнения'));
  expect(within(subject).getByText(requirement.normalized_text)).toBeVisible();
  expect(input).toHaveValue('Черновик обсуждения');
});

it('shows only the selected immutable fragment in a direct source discussion', async () => {
  server.use(
    http.get(`/api/chats/${fixtureId('chat')}/discussion/clarifications`, () =>
      HttpResponse.json(null),
    ),
    http.get(`/api/chats/${fixtureId('chat')}/discussion`, () =>
      HttpResponse.json({
        ...discussion,
        kind: 'source',
        analysis_id: null,
        requirement_id: null,
        version_id: fixtureId('v1'),
        fragment_id: fixtureId('fragment'),
        history_id: null,
        decision_id: null,
        draft_version: null,
        model_source: null,
        model_subject_id: null,
        model_view_id: null,
        model_design_scope: null,
        backlink: `/documents?version=${fixtureId('v1')}&fragment=${fixtureId('fragment')}`,
      }),
    ),
    http.get(`/api/document-versions/${fixtureId('v1')}/parsed`, () =>
      HttpResponse.json({
        file_id: fixtureId('file'),
        version_id: fixtureId('v1'),
        sha256: fixtureHash('abc'),
        parser_version: 'text-v1',
        text: 'Весь документ',
        warnings: [],
        fragments: [
          { fragment_id: fixtureId('fragment'), text: source.quote, locator: source.locator },
          { fragment_id: fixtureId('other'), text: 'Соседний фрагмент', locator: source.locator },
        ],
      }),
    ),
  );
  show();
  await screen.findByText(source.quote, { selector: '.readable-content p' });
  await userEvent.click(screen.getByText('Предмет, источники и уточнения'));
  expect(screen.getByText(source.quote, { selector: '.readable-content p' })).toBeVisible();
  expect(screen.queryByText('Соседний фрагмент')).not.toBeInTheDocument();
  expect(screen.queryByText('Уточнения A-01')).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Источник · Строки 2–3' })).toHaveAttribute(
    'href',
    `/documents?version=${fixtureId('v1')}&fragment=${fixtureId('fragment')}`,
  );
});
