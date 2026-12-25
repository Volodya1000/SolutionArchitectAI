import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import type { DocumentVersion } from '../../api/resources/documents';
import type { ExtractionSummary } from '../../api/resources/extractions';
import { fixtureHash, fixtureId } from '../../api/resources/test-network-fixtures';
import { AnalysisOption } from './analysis-option';

const version: DocumentVersion = {
  file_id: fixtureId('file'),
  task_id: fixtureId('task'),
  version_id: fixtureId('historical-version'),
  original_name: 'BRD.md',
  uploaded_at: new Date('2026-11-27T12:00:00').toISOString(),
  mime_type: 'text/markdown',
  size: 42,
  sha256: fixtureHash('source'),
  storage_key: 'fixture',
};
const run: ExtractionSummary = {
  id: fixtureId('historical-run'),
  created_at: new Date('2026-11-28T15:00:00').toISOString(),
  version_ids: [version.version_id],
  model: 'test-model',
  analysis_scope: 'Загрузка справочника',
  status: 'completed',
  configuration_current: true,
  current_pipeline_versions: null,
  pipeline_versions: null,
  error_code: null,
  progress: { completed_parts: 1, total_parts: 1 },
};
const server = setupServer(
  http.get(`/api/documents/${version.file_id}/versions`, () => HttpResponse.json([version])),
  http.get(`/api/document-versions/${version.version_id}`, () => HttpResponse.json(version)),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => server.resetHandlers());

it('names the pinned document revision while keeping the historical run as the option value', async () => {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <select aria-label="Анализ">
        <AnalysisOption run={run} />
      </select>
    </QueryClientProvider>,
  );
  const option = await screen.findByRole('option', {
    name: 'BRD.md · v1 · Анализ от 28.11.2026, 15:00:00 · Загрузка справочника',
  });
  expect(option).toHaveValue(run.id);
  expect(option).not.toHaveTextContent(version.version_id);
  expect(option).not.toHaveTextContent(run.id);
  expect(option).not.toHaveTextContent(version.sha256);
});
