import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fixtureId, fixtureHash } from '../../../shared/api/resources/test-network-fixtures';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { expect, it } from 'vitest';
import { questionSchema } from '../../../shared/api/resources/clarifications';
import { QuestionDetails } from './question-details';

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
  expect(within(previous).getByRole('link', { name: /Источник/ })).toHaveAttribute(
    'href',
    `/documents?version=${fixtureId('v1')}&fragment=${fixtureId('fragment-v1')}`,
  );
  expect(within(current).getByRole('link', { name: /Источник/ })).toHaveAttribute(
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
