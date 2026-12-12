import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import type { ExtractionSummary } from '../../shared/api/resources/extractions';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { RunStatus } from './run-status';

const run: ExtractionSummary = {
  id: fixtureId('incomplete-source'),
  status: 'failed',
  progress: { completed_parts: 2, total_parts: 8 },
  error_code: 'unavailable',
  created_at: '2026-12-11T12:00:00Z',
  model: 'model',
  version_ids: [],
  analysis_scope: '',
  configuration_current: true,
  pipeline_versions: null,
  current_pipeline_versions: null,
};
function show(warnings: string[], error = run.error_code) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RunStatus
        run={{ ...run, error_code: error }}
        coverage={{ complete: false, processed_fragments: 48, total_fragments: 189, warnings }}
      />
    </QueryClientProvider>,
  );
}

it('translates known source limitations without disguising incomplete coverage as success', () => {
  show([
    'pdf_layout_and_tables_require_manual_review',
    'cross_part_semantic_review_required',
    'pdf_pages_without_text:2,4',
  ]);
  expect(
    screen.getByText('PDF: порядок текста и таблицы требуют ручной проверки по оригиналу.'),
  ).toBeVisible();
  expect(screen.getByText('Противоречия между частями документа не проверены.')).toBeVisible();
  expect(screen.getByText(/В PDF есть страницы без текста: 2,4/)).toBeVisible();
  expect(screen.getByText(/Неполное покрытие: 48 из 189/)).toBeVisible();
  expect(screen.getByRole('status')).toHaveTextContent('Извлечение завершилось ошибкой');
  expect(screen.getByRole('alert')).toHaveTextContent('Сервис модели временно недоступен');
  expect(screen.queryByText(/Попробуйте ещё раз/)).not.toBeInTheDocument();
});

it('keeps unknown warning and failure codes in closed technical details', async () => {
  const warning = `parser_warning_${'a'.repeat(40)}`;
  const unexpectedPages = `pdf_pages_without_text:${run.id}`;
  show([warning, unexpectedPages], 'provider_unknown');
  expect(screen.getByText(warning, { exact: true })).not.toBeVisible();
  expect(screen.getByText('provider_unknown', { exact: true })).not.toBeVisible();
  expect(screen.getByText(unexpectedPages, { exact: true })).not.toBeVisible();
  expect(screen.getByRole('alert')).not.toHaveTextContent('Попробуйте ещё раз');
  await userEvent.click(screen.getByText('Технические сведения об анализе'));
  expect(screen.getByText(warning, { exact: true })).toBeVisible();
  expect(screen.getByText('provider_unknown', { exact: true })).toBeVisible();
  expect(screen.getByText(unexpectedPages, { exact: true })).toBeVisible();
  expect(screen.getByText(run.id, { exact: true })).toBeVisible();
});

it('explains unsupported generation without offering another attempt', () => {
  show([], 'unsupported');
  expect(screen.getByRole('alert')).toHaveTextContent(
    'Провайдер не поддерживает выбранный формат структурированного ответа',
  );
  expect(screen.getByRole('alert')).not.toHaveTextContent('Попробуйте ещё раз');
});

it('distinguishes all processed fragments from a failed analysis without claiming missing primary coverage', () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RunStatus
        run={{
          ...run,
          progress: { completed_parts: 8, total_parts: 8 },
          error_code: 'evidence_invalid',
        }}
        coverage={{
          complete: false,
          processed_fragments: 189,
          total_fragments: 189,
          warnings: ['cross_part_semantic_review_required'],
        }}
      />
    </QueryClientProvider>,
  );
  expect(screen.getByText(/Все 189 фрагментов источников обработаны/u)).toBeVisible();
  expect(screen.queryByText(/Неполное покрытие: 189 из 189/)).not.toBeInTheDocument();
  expect(screen.getByText('Противоречия между частями документа не проверены.')).toBeVisible();
  expect(screen.getByRole('alert')).toHaveTextContent(
    'Не удалось подтвердить основания результата',
  );
  expect(screen.getByRole('status')).toHaveTextContent('Извлечение завершилось ошибкой');
});
