import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { expect, it } from 'vitest';
import type { SourceRef } from '../../shared/api/resources/extractions';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { groupSources } from '../../shared/ui/labels/group-sources';
import { Evidence } from './evidence';

it('separates documents and versions while keeping same-page quotations addressable', async () => {
  const first: SourceRef = {
    file_id: fixtureId('doc'),
    version_id: fixtureId('v1'),
    fragment_id: fixtureId('f1'),
    sha256: null,
    locator: { kind: 'page', start: 2, end: 2, section: '', path: '' },
    quote: 'Первое условие на странице',
    status: 'verified',
    reason: null,
  };
  const sources = [
    first,
    { ...first, fragment_id: fixtureId('f2'), quote: 'Второе условие на странице' },
    { ...first, version_id: fixtureId('v2'), fragment_id: fixtureId('f3'), quote: 'Другая версия' },
    {
      ...first,
      file_id: fixtureId('another-doc'),
      fragment_id: fixtureId('f4'),
      quote: 'Другой документ',
      status: 'unverified' as const,
    },
  ];
  expect(
    groupSources(sources).map(([, entries]) => entries.map(({ source }) => source.fragment_id)),
  ).toEqual([[first.fragment_id, fixtureId('f2')], [fixtureId('f3')], [fixtureId('f4')]]);
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <Evidence
          sources={sources}
          originalText="Полная исходная формулировка"
          runId={fixtureId('run')}
          requirementId={fixtureId('requirement')}
          requirementText="Нормализованная формулировка"
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByText('Есть неподтверждённые цитаты. Проверьте исходный текст.')).toBeVisible();
  await userEvent.click(screen.getByText('Цитаты (4)'));
  for (const source of sources) {
    expect(
      screen.getByRole('link', { name: `Открыть цитату · Страница 2 · ${source.quote}` }),
    ).toHaveAttribute(
      'href',
      `/documents?version=${source.version_id}&fragment=${source.fragment_id}&run=${fixtureId('run')}`,
    );
  }
  await userEvent.click(screen.getByText('Оригинал формулировки'));
  expect(screen.getByText('Полная исходная формулировка')).toBeVisible();
});

it('numbers identical text citations across saved versions without repeating their text', async () => {
  const quote = 'Часы работы музея';
  const versions = [fixtureId('opening-v1'), fixtureId('opening-v2')];
  const sources: SourceRef[] = versions.map((versionId) => ({
    file_id: fixtureId('schedule'),
    version_id: versionId,
    fragment_id: fixtureId('opening'),
    sha256: null,
    locator: { kind: 'lines', start: 5, end: 5, section: 'Расписание', path: '' },
    quote,
    status: 'verified',
    reason: null,
  }));
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <Evidence
          sources={sources}
          originalText={quote}
          runId={fixtureId('run')}
          requirementId={fixtureId('hours')}
          requirementText={quote}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await userEvent.click(screen.getByText('Цитаты (2)'));
  expect(screen.getAllByRole('link')).toHaveLength(2);
  for (const [index, versionId] of versions.entries()) {
    expect(screen.getByRole('link', { name: 'Цитата ' + (index + 1) })).toHaveAttribute(
      'href',
      `/documents?version=${versionId}&fragment=${fixtureId('opening')}&run=${fixtureId('run')}`,
    );
  }
  expect(screen.queryByText(quote, { exact: false })).toBeNull();
});
