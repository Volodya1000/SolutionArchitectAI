import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fixtureId, fixtureHash } from '../../../shared/api/resources/test-network-fixtures';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { expect, it } from 'vitest';
import { questionSchema } from '../../../shared/api/resources/clarifications';
import { QuestionDetails } from './question-details';

it('links each verified document fragment once by citation even at the same location in two versions', async () => {
  const run = fixtureId('run');
  const source = {
    file_id: fixtureId('file'),
    version_id: fixtureId('v1'),
    sha256: fixtureHash('brd'),
    fragment_id: fixtureId('opening'),
    locator: { kind: 'lines', start: 5, end: 5, section: 'Расписание' },
    quote: 'Открытие музея в 10:00.',
    status: 'verified',
    reason: null,
  };
  const second = { ...source, fragment_id: fixtureId('closing'), quote: 'Закрытие музея в 20:00.' };
  const revised = { ...source, version_id: fixtureId('v2'), sha256: fixtureHash('revised') };
  const question = questionSchema.parse({
    id: fixtureId('hours'),
    gap_key: 'schedule',
    revision: 1,
    text: 'Как показать часы работы?',
    basis: 'Уточнить расписание.',
    dependent_decision: 'Часы работы',
    blocking: true,
    status: 'open',
    requirement_ids: [fixtureId('hours-requirement')],
    sources: [
      source,
      second,
      revised,
      source,
      { ...source, fragment_id: fixtureId('invalid'), status: 'unverified' },
    ],
    previous_basis: null,
    previous_sources: [],
    mandatory_conflict: null,
    source_fingerprints: {},
    requirement_fingerprints: {},
    requirement_basis_fingerprints: {},
  });
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <QuestionDetails question={question} runId={run} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getAllByRole('link', { name: /^Цитата / })).toHaveLength(3);
  for (const [index, item] of [source, second, revised].entries()) {
    expect(screen.getByRole('link', { name: 'Цитата ' + (index + 1) })).toHaveAttribute(
      'href',
      `/documents?version=${item.version_id}&fragment=${item.fragment_id}&run=${run}`,
    );
  }
  await userEvent.click(screen.getByText('Источники вопроса: 5'));
  expect(screen.getByRole('link', { name: 'Открыть источник 2' })).toHaveAttribute(
    'href',
    `/documents?version=${second.version_id}&fragment=${second.fragment_id}&run=${run}`,
  );
  expect(screen.getByText(second.quote)).toBeVisible();
  expect(screen.getByText('Цитата не подтверждена исходным текстом.')).toBeVisible();
  expect(screen.queryByRole('link', { name: /Строк[аи] \d/ })).toBeNull();
});

it('keeps old and new source wording comparable without binding an old version to the current analysis', async () => {
  const source = {
    file_id: fixtureId('file'),
    version_id: fixtureId('v2'),
    sha256: fixtureHash('new-hash'),
    fragment_id: fixtureId('fragment-v2'),
    locator: { kind: 'lines', start: 1, end: 1, section: 'Срок' },
    quote: 'Хранить отчёты 7 дней, удаление разрешено администратору.',
    status: 'verified',
    reason: null,
  };
  const question = questionSchema.parse({
    source_fingerprints: {},
    requirement_fingerprints: {},
    requirement_basis_fingerprints: {},
    mandatory_conflict: null,

    id: fixtureId('question'),
    gap_key: 'retention',
    revision: 2,
    text: 'Каков срок хранения?',
    basis: 'Требуется уточнить срок.',
    previous_basis: 'Требуется уточнить срок.',
    dependent_decision: 'Хранилище',
    blocking: true,
    status: 'open',
    requirement_ids: [fixtureId('r1')],
    sources: [source],
    previous_sources: [
      {
        ...source,
        version_id: fixtureId('v1'),
        sha256: fixtureHash('old-hash'),
        fragment_id: fixtureId('fragment-v1'),
        quote: 'Хранить отчёты 30 дней.',
      },
    ],
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <QuestionDetails
          question={question}
          runId={fixtureId('current-run')}
          compactSources={false}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByText('Хранить отчёты 30 дней.')).not.toBeVisible();
  await userEvent.click(screen.getByText('Изменение основания'));
  const oldQuote = screen.getByText('Хранить отчёты 30 дней.');
  expect(oldQuote).toBeVisible();
  await userEvent.click(screen.getByText('Источники вопроса: 1'));
  expect(screen.getByText(source.quote)).toBeVisible();
  const sourceCards = screen.getAllByRole('article');
  const previous = sourceCards.find((card) => within(card).queryByText('Хранить отчёты 30 дней.'));
  const current = sourceCards.find((card) => within(card).queryByText(source.quote));
  if (!previous || !current) throw new Error('Both source quotations must have their own card');
  expect(within(previous).getByRole('link', { name: 'Открыть источник' })).toHaveAttribute(
    'href',
    `/documents?version=${fixtureId('v1')}&fragment=${fixtureId('fragment-v1')}`,
  );
  expect(within(current).getByRole('link', { name: 'Открыть источник' })).toHaveAttribute(
    'href',
    `/documents?version=${fixtureId('v2')}&fragment=${fixtureId('fragment-v2')}&run=${fixtureId('current-run')}`,
  );
});

it('keeps the performance target separate from missing measurements', async () => {
  const requirementId = fixtureId('n01');
  const question = questionSchema.parse({
    id: fixtureId('measurement-question'),
    gap_key: 'measurement',
    revision: 1,
    text: 'Подтверждено ли время ответа?',
    basis: 'Замера для 10 одновременных аналитиков пока нет.',
    dependent_decision: 'Риск задержки свыше 5 секунд; нужен контрольный прогон.',
    blocking: true,
    requirement_ids: [requirementId],
    sources: [],
    status: 'open',
    previous_basis: null,
    previous_sources: [],
    mandatory_conflict: null,
    source_fingerprints: {},
    requirement_fingerprints: {},
    requirement_basis_fingerprints: {},
  });
  render(
    <MemoryRouter>
      <QuestionDetails
        question={question}
        runId={fixtureId('run')}
        requirements={[
          {
            id: requirementId,
            category: 'non_functional',
            status: 'needs_review',
            sources: [],
            original_text: 'N-01: до 5 секунд при 10 одновременных аналитиках.',
            normalized_text: 'Цель: до 5 секунд при 10 одновременных аналитиках.',
          },
        ]}
      />
    </MemoryRouter>,
  );
  await userEvent.click(screen.getByText('Почему это важно'));
  expect(screen.getByText(/Цель: до 5 секунд при 10 одновременных аналитиках/)).toBeVisible();
  expect(screen.getByText('Замера для 10 одновременных аналитиков пока нет.')).toBeVisible();
  expect(screen.getByText(/Решение принимает архитектор/)).toBeVisible();
  expect(screen.queryByText('Замер подтверждён')).not.toBeInTheDocument();
});

it('separates the decision from the complete wording of a mandatory conflict', async () => {
  const text = 'Сроки расходятся. Какой срок действует?\nРаздел 2: «24 часа»';
  const question = questionSchema.parse({
    id: fixtureId('conflict'),
    gap_key: 'period',
    revision: 1,
    text,
    basis: 'В договоре и регламенте разные сроки.',
    dependent_decision: 'Снятие резерва',
    mandatory_conflict: 'Договор требует 24 часа, регламент — 48 часов.',
    blocking: true,
    status: 'open',
    sources: [],
    requirement_ids: [fixtureId('period')],
    previous_basis: null,
    previous_sources: [],
    source_fingerprints: {},
    requirement_fingerprints: {},
    requirement_basis_fingerprints: {},
  });
  render(
    <MemoryRouter>
      <QuestionDetails question={question} runId={fixtureId('run')} />
    </MemoryRouter>,
  );
  expect(screen.getByRole('heading', { name: 'Какой срок действует?' })).toBeVisible();
  expect(screen.getByRole('alert')).toHaveTextContent('24 часа, регламент — 48 часов');
  expect(screen.getByText(question.basis)).not.toBeVisible();
  await userEvent.click(screen.getByText('Полный вопрос и основание'));
  expect(screen.getByText(text, { normalizer: (value) => value })).toBeVisible();
  expect(screen.getByText(question.basis)).toBeVisible();
});
