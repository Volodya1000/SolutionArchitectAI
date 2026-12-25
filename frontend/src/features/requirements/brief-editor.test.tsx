import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import type { Requirement } from '../../shared/api/resources/extractions';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { ExtractionResult } from './extraction-result';

const original = 'Необходимо отметить, что товар хранят на складе ровно 10 дней.';
const concise = 'Товар хранят на складе ровно 10 дней.';
const run = fixtureId('completed-run');
const item: Requirement = {
  id: fixtureId('warehouse'),
  category: 'functional',
  status: 'needs_review',
  original_text: original,
  normalized_text: original,
  sources: [
    {
      file_id: fixtureId('stock'),
      version_id: fixtureId('version'),
      fragment_id: fixtureId('fragment'),
      sha256: 'f'.repeat(64),
      locator: { kind: 'lines', start: 1, end: 1, section: '', path: '' },
      quote: original,
      status: 'verified',
      reason: null,
    },
  ],
};

const basis = { revision: 0, fingerprint: 'a'.repeat(64) };
const brief = { ...basis, requirement_id: item.id, suggestion: concise, selected_text: null };
const path = '/api/extractions/' + run + '/briefs';
const choose = path + '/' + item.id;
const server = setupServer(
  http.get(path, () => HttpResponse.json([brief])),
  http.get('/api/extractions/' + run + '/requirement-refinements', () => HttpResponse.json([])),
  http.get(
    '/api/document-versions/' + fixtureId('version'),
    () => new HttpResponse(null, { status: 404 }),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

async function openComparison(name: string = 'Кратко · Сверить с оригиналом') {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <ExtractionResult runId={run} candidates={[item]} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await userEvent.click(await screen.findByRole('button', { name }));
  return within(screen.getByRole('dialog', { name: 'Сравнение формулировок' }));
}

it('compares with the unchanged quote, edits the wording and can restore the original', async () => {
  const edited = 'Склад хранит товар ровно 10 дней.';
  const writes: unknown[] = [];
  server.use(
    http.put(choose, async ({ request }) => {
      writes.push(await request.json());
      return HttpResponse.json({
        ...brief,
        revision: writes.length,
        selected_text: writes.length === 1 ? edited : null,
      });
    }),
  );
  const dialog = await openComparison();
  expect(dialog.getByText(original)).toBeVisible();
  const input = dialog.getByRole('textbox', { name: 'Краткая формулировка' });
  expect(input).toHaveValue(concise);
  await userEvent.clear(input);
  await userEvent.type(input, edited);
  await userEvent.click(dialog.getByRole('button', { name: 'Использовать краткую версию' }));
  expect(await screen.findByText(edited)).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Кратко · Сравнить и изменить' }));
  expect(within(screen.getByRole('dialog')).getByText(original)).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Оставить оригинал' }));
  expect(await screen.findByRole('button', { name: 'Сократить формулировку' })).toBeVisible();
  expect(screen.getAllByText(original)).toHaveLength(1);
  expect(screen.queryByText(edited)).not.toBeInTheDocument();
  expect(writes).toEqual([
    { ...basis, text: edited },
    { ...basis, revision: 1, text: null },
  ]);
});

it('does not replace an edit when the model loses a constraint', async () => {
  server.use(
    http.post(choose + '/suggest', () =>
      HttpResponse.json({ reason: 'conditions_changed', terms: ['10'] }),
    ),
  );
  const dialog = await openComparison();
  await userEvent.click(dialog.getByRole('button', { name: 'Предложить с ИИ' }));
  expect(await dialog.findByRole('alert')).toHaveTextContent(/важные условия.+10/u);
  expect(dialog.getByRole('textbox')).toHaveValue(concise);
  expect(dialog.getByText(original)).toBeVisible();
});

it('keeps the exact original when there is no automatic reduction and generation fails', async () => {
  server.use(
    http.get(path, () => HttpResponse.json([{ ...brief, suggestion: null }])),
    http.post(choose + '/suggest', () => new HttpResponse(null, { status: 502 })),
  );
  const dialog = await openComparison('Сократить формулировку');
  await userEvent.click(dialog.getByRole('button', { name: 'Предложить с ИИ' }));
  expect(await dialog.findByRole('alert')).toHaveTextContent(/вручную/u);
  expect(dialog.getByRole('textbox')).toHaveValue('');
  expect(dialog.getByText(original)).toBeVisible();
  await userEvent.click(dialog.getByRole('button', { name: 'Закрыть' }));
  expect(screen.getAllByText(original)).toHaveLength(1);
});
