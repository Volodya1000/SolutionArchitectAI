import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { expect, it } from 'vitest';
import type { Requirement } from '../../shared/api/resources/extractions';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { ExtractionResult } from './extraction-result';

it('keeps local candidate labels stable through filtering and preserves source links', async () => {
  const candidates: Requirement[] = ['Продажи', 'Справочник'].map((text, index) => ({
    id: fixtureId(`requirement-${index}`),
    category: 'functional',
    status: 'needs_review',
    original_text: text,
    normalized_text: text,
    sources: [
      {
        file_id: fixtureId('file'),
        version_id: fixtureId('old-version'),
        fragment_id: fixtureId('old-fragment'),
        sha256: null,
        locator: { kind: 'lines', start: index + 1, end: index + 1, section: '', path: '' },
        quote: text,
        status: 'verified',
        reason: null,
      },
    ],
  }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ExtractionResult candidates={candidates} runId={fixtureId('old-run')} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByText('Кандидат №1')).toBeVisible();
  await userEvent.type(
    screen.getByRole('searchbox', { name: /^Поиск требований в активной категории:/ }),
    'Справочник',
  );
  const row = screen.getByRole('row', { name: /Кандидат №2/ });
  expect(within(row).getByRole('link', { name: 'Открыть цитату' })).toHaveAttribute(
    'href',
    `/documents?version=${fixtureId('old-version')}&fragment=${fixtureId('old-fragment')}&run=${fixtureId('old-run')}`,
  );
  expect(screen.queryByText('Кандидат №1')).not.toBeInTheDocument();
  expect(within(row).queryByText(candidates[1]!.id, { exact: false })).not.toBeInTheDocument();
});

it('filters one source version without losing the other document or shared evidence', async () => {
  const version = fixtureId('doc-two-version');
  function source(file: string, id: string) {
    return {
      file_id: fixtureId(file),
      version_id: id,
      fragment_id: fixtureId(file + '-fragment'),
      sha256: null,
      locator: null,
      quote: 'Сверить',
      status: 'verified' as const,
      reason: null,
    };
  }
  const fromA = source('doc-one', fixtureId('doc-one-version'));
  const fromB = source('doc-two', version);
  const candidates: Requirement[] = [[fromA], [fromB], [fromA, fromB]].map((sources, index) => ({
    id: fixtureId('req-' + index),
    category: 'functional',
    status: 'needs_review',
    original_text: 'Требование ' + (index + 1),
    normalized_text: 'Требование ' + (index + 1),
    sources,
  }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ExtractionResult candidates={candidates} runId={fixtureId('current-run')} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const filter = screen.getByRole('combobox', { name: 'Источник требований' });
  await userEvent.selectOptions(filter, version);
  expect(screen.queryByText('Требование 1')).not.toBeInTheDocument();
  expect(screen.getByText('Требование 2')).toBeVisible();
  expect(screen.getByText('Требование 3')).toBeVisible();
  await userEvent.selectOptions(filter, '');
  expect(screen.getByText('Требование 1')).toBeVisible();
});

it('finds a code retained in verified table evidence', async () => {
  const candidate: Requirement = {
    id: fixtureId('coded'),
    category: 'functional',
    status: 'needs_review',
    original_text: 'Загрузить справочник.',
    normalized_text: 'Ежедневная загрузка справочника.',
    sources: [
      {
        file_id: null,
        version_id: null,
        fragment_id: fixtureId('fragment'),
        sha256: null,
        locator: null,
        quote: '| R-02 | Загрузить справочник. |',
        status: 'verified',
        reason: null,
      },
    ],
  };
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ExtractionResult candidates={[candidate]} runId={fixtureId('run')} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await userEvent.type(
    screen.getByRole('searchbox', { name: /^Поиск требований в активной категории:/ }),
    'R-02',
  );
  expect(screen.getByRole('row', { name: /R-02/ })).toBeVisible();
});

it('searches ID, original and normalized wording within the category and resets a missed search', async () => {
  const candidate: Requirement = {
    id: fixtureId('search'),
    category: 'non_functional',
    status: 'needs_review',
    original_text: 'Исходное условие на десять аналитиков',
    normalized_text: 'Сводка готова за пять секунд',
    sources: [],
  };
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ExtractionResult candidates={[candidate]} runId={fixtureId('run')} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Нефункциональные 1' }));
  const search = screen.getByRole('searchbox', { name: /активной категории: Нефункциональные/ });
  for (const text of [candidate.id, 'десять аналитиков', 'пять секунд', 'Кандидат №1']) {
    await user.clear(search);
    await user.type(search, text);
    expect(screen.getByRole('row', { name: /Сводка готова/ })).toBeVisible();
  }
  await user.clear(search);
  await user.type(search, 'нет такого');
  expect(screen.getByText('Кандидатов: 0')).toBeVisible();
  expect(screen.getByText(/В этой вкладке совпадений нет/)).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Сбросить поиск' }));
  expect(search).toHaveValue('');
  expect(screen.getByRole('button', { name: 'Нефункциональные 1' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  expect(screen.getByRole('row', { name: /Сводка готова/ })).toBeVisible();
});
