import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { setupServer } from 'msw/node';
import { http, HttpResponse } from 'msw';
import { TaskContext, createTaskScope } from '../../shared/api/scope/task-context';
import type { MemoryEntry } from '../../shared/api/resources/decision-memory';
import { DecisionCard } from './decision-card';
import { historicalDecisionFixture } from './memory-real-test-fixtures';
import { memoryEntry } from './memory-test-fixtures';

const server = setupServer();
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function show(entry: MemoryEntry = historicalDecisionFixture.entry) {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <TaskContext value={createTaskScope(historicalDecisionFixture.task_id)}>
        <MemoryRouter>
          <DecisionCard entry={entry} version={3} chatId={undefined} />
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
  return screen.getByRole('region', { name: 'Основание выбора' });
}

it('shows the exact reviewed historical requirement once, with one code and no table syntax', async () => {
  const entry = historicalDecisionFixture.entry;
  const before = structuredClone(entry);
  const narrative = show(entry);
  expect(
    screen.getByRole('heading', { name: 'Загрузчик справочника подразделений' }),
  ).toBeVisible();
  expect(
    narrative.textContent?.match(/Получать полный справочник подразделений каждый день в 06:00/gu),
  ).toHaveLength(1);
  expect(narrative.textContent?.match(/R-02/gu)).toHaveLength(1);
  expect(narrative.textContent).not.toContain('|');
  expect(within(narrative).queryByRole('heading', { name: 'Почему так' })).not.toBeInTheDocument();
  expect(
    within(narrative).getByText(/Выделить отдельно развёртываемый внутренний компонент/u),
  ).toBeVisible();
  expect(screen.getByRole('link', { name: 'Открыть источник' })).toBeVisible();
  expect(screen.queryByRole('link', { name: /R-02/u })).not.toBeInTheDocument();
  const original = screen.getByRole('group', { name: 'Исходная запись' });
  expect(within(original).getByText(/^Component \[/u)).not.toBeVisible();
  await userEvent.click(screen.getByText('Исходная запись и история'));
  expect(within(original).getByText(/^Component \[/u)).toBeVisible();
  expect(entry).toEqual(before);
});

it('shows a long title to its end and records identical wording only once in history', async () => {
  const entry = memoryEntry();
  entry.display_title =
    'Вызов из публичного интерфейса к каталогу проходит через сервис получения карточки, ' +
    'который обращается к внешнему каталогу через порт 8443.';
  entry.decision.proposal = entry.rationale;
  const requirement = entry.requirements[0]!;
  requirement.normalized_text = requirement.original_text;
  show(entry);
  expect(screen.getByRole('heading', { name: entry.display_title })).toBeVisible();
  await userEvent.click(screen.getByText('Исходная запись и история'));
  const original = within(screen.getByRole('group', { name: 'Исходная запись' }));
  expect(original.getByText(entry.rationale, { selector: 'pre' })).toBeVisible();
  expect(original.getByText('Решение и обоснование совпадают')).toBeVisible();
  expect(original.getByText('Принятая и исходная формулировки совпадают')).toBeVisible();
});

it('keeps both verbatim records when even one port differs', async () => {
  const entry = memoryEntry();
  entry.decision.proposal = 'Сервис обращается к каталогу через порт 443.';
  entry.rationale = 'Сервис обращается к каталогу через порт 8443.';
  show(entry);
  await userEvent.click(screen.getByText('Исходная запись и история'));
  const original = within(screen.getByRole('group', { name: 'Исходная запись' }));
  expect(original.getByText(entry.decision.proposal)).toBeVisible();
  expect(original.getByText(entry.rationale)).toBeVisible();
});

it('preserves different reasons, source facts, numeric values and alternative roles', () => {
  const entry = memoryEntry();
  entry.requirements[0]!.normalized_text = 'Значение 13.5. Не требуется отключать очередь.';
  entry.requirements[0]!.original_text = entry.requirements[0]!.normalized_text;
  entry.rationale = 'Не требуется отключать очередь. Условие действует только при отказе узла.';
  entry.decision.alternative = 'Требуется отключать очередь.';
  entry.sources[0]!.quote = '3.5. Требуется отключать очередь.';
  entry.requirements[0]!.evidence[0]!.quote = entry.sources[0]!.quote;
  const narrative = show(entry);
  expect(
    within(narrative).getByText('Значение 13.5. Не требуется отключать очередь.'),
  ).toBeVisible();
  expect(within(narrative).getByText(entry.rationale)).toBeVisible();
  expect(within(narrative).getByText(entry.decision.alternative, { exact: true })).toBeVisible();
  expect(within(narrative).getByText('3.5. Требуется отключать очередь.')).toBeVisible();
});

it('keeps different requirement codes, rules and sources with identical wording', () => {
  const entry = memoryEntry();
  const requirement = entry.requirements[0]!;
  requirement.normalized_text = 'Использовать TLS.';
  requirement.original_text = 'Использовать TLS.';
  entry.requirements.push({
    ...structuredClone(requirement),
    id: 'b0000000-0000-4000-8000-000000000003',
    code: 'R-03',
  });
  entry.sources.push({
    ...structuredClone(entry.sources[0]!),
    id: 'b0000000-0000-4000-8000-000000000004',
    quote: '| SEC-01 | Использовать TLS. |',
  });
  entry.rules.push({
    id: 'b0000000-0000-4000-8000-000000000005',
    revision: 1,
    code: 'SEC-01',
    summary: 'Защита канала',
    text: 'Использовать TLS.',
    mandatory: true,
    evidence: [],
    exceptions: [],
    formalization: {
      status: 'unformalized',
      language: null,
      expression: null,
      validator_id: null,
      validator_version: null,
    },
  });
  const narrative = show(entry);
  expect(within(narrative).getByRole('heading', { name: 'R-02' })).toBeVisible();
  expect(within(narrative).getByRole('heading', { name: 'R-03' })).toBeVisible();
  expect(within(narrative).getByRole('heading', { name: 'SEC-01' })).toBeVisible();
  expect(within(narrative).getByText('Защита канала')).toBeVisible();
  expect(within(narrative).getByText('SEC-01: Использовать TLS.')).toBeVisible();
  expect(
    within(screen.getByRole('region', { name: 'R-02' })).getByRole('link', { name: /^BRD.md ·/u }),
  ).toBeVisible();
  expect(screen.getAllByRole('link', { name: /^BRD.md ·/u })).toHaveLength(3);
});

it('does not suppress a different generated reason or code value', () => {
  const entry = structuredClone(historicalDecisionFixture.entry);
  entry.rationale += ' Дополнительно требуется контроль результата.';
  entry.decision.proposal += ' Дополнительно требуется контроль результата.';
  entry.sources[0]!.quote = '| R-03 | Отдельное условие |';
  entry.requirements[0]!.evidence[0]!.quote = entry.sources[0]!.quote;
  const narrative = show(entry);
  expect(within(narrative).getByRole('heading', { name: 'Почему так' })).toBeVisible();
  expect(within(narrative).getByText(/Дополнительно требуется контроль результата/u)).toBeVisible();
  expect(within(narrative).getByText('R-03: Отдельное условие')).toBeVisible();
});

it('retains verification warning when an identical source quotation is folded into its ground', () => {
  const entry = structuredClone(historicalDecisionFixture.entry);
  entry.requirements[0]!.evidence[0]!.evidence_status = 'unverified';
  entry.sources[0]!.evidence_status = 'unverified';
  const narrative = show(entry);
  expect(within(narrative).getByText('Цитата не подтверждена исходным текстом.')).toBeVisible();
  expect(screen.getByRole('link', { name: 'Открыть источник' })).toBeVisible();
});

it('distinguishes two versions of the same source and location under their owning requirement', async () => {
  const entry = memoryEntry();
  const first = entry.sources[0]!;
  first.locator = { kind: 'lines', start: 3, end: 3, section: '', path: '' };
  const second = {
    ...structuredClone(first),
    id: 'c0000000-0000-4000-8000-000000000002',
    version_id: 'c0000000-0000-4000-8000-000000000003',
    quote: 'Уточнённый источник второй версии.',
  };
  entry.requirements[0]!.evidence.push(second);
  entry.sources.push(second);
  const metadata = (versionId: string, uploadedAt: string) => ({
    version_id: versionId,
    file_id: first.document_id,
    task_id: historicalDecisionFixture.task_id,
    original_name: 'BRD.md',
    sha256: 'a'.repeat(64),
    mime_type: 'text/markdown',
    size: 10,
    storage_key: `source/${versionId}`,
    uploaded_at: uploadedAt,
  });
  const versions = [
    metadata(second.version_id, '2026-12-11T10:00:00Z'),
    metadata(first.version_id, '2026-12-10T10:00:00Z'),
  ];
  server.use(
    http.get('/api/tasks/:task/document-versions/:version', ({ params }) =>
      HttpResponse.json(versions.find((item) => item.version_id === params['version'])),
    ),
    http.get('/api/tasks/:task/documents/:document/versions', () => HttpResponse.json(versions)),
  );
  show(entry);
  const ground = screen.getByRole('region', { name: 'R-02' });
  const older = await within(ground).findByRole('link', { name: 'BRD.md · v1 · Цитата 1' });
  const newer = await within(ground).findByRole('link', { name: 'BRD.md · v2 · Цитата 2' });
  expect(new URL(older.getAttribute('href')!, 'http://localhost').searchParams.get('version')).toBe(
    first.version_id,
  );
  expect(new URL(newer.getAttribute('href')!, 'http://localhost').searchParams.get('version')).toBe(
    second.version_id,
  );
  expect(within(ground).queryByText(/Строка 3/)).toBeNull();
  await userEvent.click(screen.getByText('Исходная запись и история'));
  await userEvent.click(screen.getByText('Идентификаторы, версии и исходные фрагменты'));
  expect(screen.getAllByText('Строка 3')).toHaveLength(2);
});
