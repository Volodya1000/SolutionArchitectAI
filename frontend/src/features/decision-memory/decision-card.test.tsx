import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { expect, it } from 'vitest';
import { TaskContext, createTaskScope } from '../../shared/api/task-context';
import type { MemoryEntry } from '../../shared/api/decision-memory';
import { DecisionCard } from './decision-card';
import { historicalDecisionFixture } from './memory-real-test-fixtures';
import { memoryEntry } from './memory-test-fixtures';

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
    within(screen.getByRole('region', { name: 'R-02' })).getByRole('link', { name: 'BRD.md' }),
  ).toBeVisible();
  expect(screen.getAllByRole('link', { name: 'BRD.md' })).toHaveLength(3);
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
