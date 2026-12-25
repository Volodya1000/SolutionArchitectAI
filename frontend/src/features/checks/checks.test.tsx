import { expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { zArchitectureModel } from '../../shared/api/generated/zod.gen';
import { fixtureId, fixtureHash } from '../../shared/api/resources/test-network-fixtures';
import type { Journal, Report } from '../../shared/api/resources/checks';
import { summary, latestChecks } from '../../shared/api/queries/checks';
import { CheckForm } from './check-form';

const draft = { kind: 'draft' as const, version: 2, digest: fixtureHash('draft') };
const empty: Journal = { draft, version: 2, current_ids: [], issues: [], history: [], risks: [] };
const id = fixtureId('command');
function entry(outcome: Report['outcome']): Report {
  return {
    command: {
      task_id: fixtureId('task'),
      draft,
      operation_id: id,
      declaration: {
        kind: 'deadline',
        revision: 1,
        source_id: fixtureId('pin'),
        requirement_id: fixtureId('requirement'),
        flow_id: fixtureId('flow'),
        limit: '08:10',
        zone: 'UTC',
        applies_to: null,
        excluded_conditions: '',
      },
    },
    access: 'read',
    actual: '08:09',
    author: 'Архитектор',
    actor_id: fixtureId('actor'),
    created_at: '2026-12-14T11:30:00Z',
    flow: 'Бронирование',
    requirement: 'Срок',
    outcome,
    verified: true,
    validator: 'deadline',
    dependency_digest: fixtureHash('deps'),
    source: {
      id: fixtureId('pin'),
      document_id: fixtureId('doc'),
      version_id: fixtureId('v'),
      path: '',
      section: '',
      quote: 'Не позднее 08:10',
      sha256: fixtureHash('file'),
      evidence_status: 'verified',
    },
  };
}
it('отделяет структурную ошибку от пустого, устаревшего и незавершённого запуска', () => {
  expect(summary({ ...empty, draft: null })).toBe('Ошибка структуры');
  expect(summary(empty)).toBe('Сроки не проверены');
  expect(summary({ ...empty, history: [entry('passed')] })).toBe('Сроки не проверены');
  expect(summary({ ...empty, current_ids: [id], history: [entry('not_run')] })).toBe(
    'Недостаточно данных',
  );
});
it('учитывает последнее объявление для потока и сохраняет независимое нарушение', () => {
  const second = entry('violation');
  second.command.operation_id = fixtureId('other');
  second.command.declaration.flow_id = fixtureId('other flow');
  const passed = entry('passed');
  const older = entry('violation');
  older.command.operation_id = fixtureId('previous');
  const history = [passed, older, second];
  const journal = { ...empty, history, current_ids: history.map((r) => r.command.operation_id) };
  expect(latestChecks(journal)).toEqual([passed, second]);
  expect(summary(journal)).toBe('Нарушение срока');
});
function checkModel(name: string) {
  return zArchitectureModel.parse({
    workspace_id: fixtureId(name),
    name,
    requirements: [
      {
        id: fixtureId('req'),
        revision: 1,
        category: 'functional',
        original_text: name,
        normalized_text: name,
        code: null,
        coverage: {},
        status: 'accepted',
        evidence: [{ ...entry('passed').source, quote: name }],
      },
    ],
    relationships: [
      {
        kind: 'data_flow',
        name,
        id: fixtureId('flow'),
        source_id: fixtureId('from'),
        target_id: fixtureId('to'),
        semantics: { access_mode: 'read', interaction_id: null, interface_id: null },
        quality: {},
        approval: {},
        alias: null,
        provenance: { author: 'User', kind: 'manual' },
      },
    ],
    scope: null,
    analysis: null,
    check_report: { approval: {} },
  });
}

it.each(['B · Переговорные', 'C · Выдача оборудования'])(
  '%s — правило и подтверждение не выбраны',
  async (name) => {
    const model = checkModel(name);
    render(
      <CheckForm
        model={model}
        send={() => {
          throw Error('Unexpected submission');
        }}
        busy={false}
      />,
    );
    expect(screen.getByRole('searchbox', { name: 'Найти требование' })).toHaveValue('');
    expect(
      screen.getByRole('button', { name: /Подтвердить привязку/ }),
    ).toHaveAccessibleDescription('Выберите требование.');
    expect(screen.getByText(/время отклика в секундах/i)).toBeVisible();
    expect(screen.getByLabelText('Проверяемый поток')).toHaveValue('');
    expect(screen.getByLabelText('Не позднее')).toHaveValue('');
    expect(screen.getByRole('button', { name: 'Подтвердить привязку и проверить' })).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText('Способ проверки'), 'reading');
    expect(screen.getByLabelText('Проверяемый поток')).toHaveValue('');
    expect(screen.getByText(/Например, архитектор/)).toBeVisible();
    expect(screen.queryByLabelText('Не позднее')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Подтвердить проверенную часть' })).toBeDisabled();
  },
);

it('ищет по исходному тексту, показывает полный контекст и отправляет только выбранную привязку', async () => {
  const user = userEvent.setup();
  const model = checkModel('R-01. График поставок.');
  const previous = model.requirements[0]!;
  const quote = 'до 08:10';
  const original = `R-02. ${'Подтвердить график поставок. '.repeat(9)} Отчёт нужен ${quote} по Москве.`;
  const source = {
    ...previous.evidence[0]!,
    id: fixtureId('selected-pin'),
    original_name: 'График.md',
    quote,
  };
  const selected = {
    ...previous,
    id: fixtureId('selected-req'),
    code: 'R-02',
    revision: 3,
    original_text: original,
    normalized_text: 'Подготовить отчёт к началу смены.',
    evidence: [source],
  };
  const send = vi.fn();
  render(
    <CheckForm model={{ ...model, requirements: [previous, selected] }} send={send} busy={false} />,
  );
  const submit = screen.getByRole('button', { name: /Подтвердить привязку/ });
  await user.type(screen.getByRole('searchbox', { name: 'Найти требование' }), 'по Москве');
  expect(screen.queryByRole('button', { name: /R-01/ })).not.toBeInTheDocument();
  const requirement = screen.getByRole('button', { name: /R-02/ });
  expect(requirement).toHaveTextContent('График.md');
  expect(requirement).toHaveTextContent('ред. 3');
  await user.click(requirement);
  expect(submit).toHaveAccessibleDescription('Выберите точную цитату из документа.');
  await user.click(screen.getByRole('button', { name: /до 08:10/ }));
  expect(screen.getByText(quote, { selector: 'mark' })).toBeVisible();
  expect(screen.getByRole('group', { name: 'Точная цитата' })).toHaveTextContent(
    'Отчёт нужен до 08:10 по Москве.',
  );
  expect(submit).toHaveAccessibleDescription('Выберите проверяемый поток.');
  await user.selectOptions(screen.getByLabelText('Проверяемый поток'), fixtureId('flow'));
  await user.type(screen.getByLabelText('Не позднее'), '08:10');
  await user.selectOptions(screen.getByLabelText('Часовой пояс'), 'Europe/Moscow');
  await user.click(submit);
  expect(send).toHaveBeenCalledExactlyOnceWith({
    kind: 'deadline',
    requirement_id: selected.id,
    revision: 3,
    source_id: source.id,
    flow_id: fixtureId('flow'),
    limit: '08:10',
    zone: 'Europe/Moscow',
    excluded_conditions: '',
    applies_to: null,
  });
  await user.click(screen.getByRole('button', { name: 'Сменить требование' }));
  expect(screen.getByLabelText('Проверяемый поток')).toHaveValue('');
  expect(screen.getByLabelText('Не позднее')).toHaveValue('');
  expect(submit).toBeDisabled();
});

it('не подставляет прежний срок из другой редакции требования', () => {
  const model = checkModel('Показать данные');
  const previous = entry('passed');
  previous.command.declaration.requirement_id = model.requirements[0]!.id;
  previous.command.declaration.revision = 2;
  render(<CheckForm model={model} previous={previous} send={vi.fn()} busy={false} />);
  expect(screen.getByRole('button', { name: /Подтвердить привязку/ })).toHaveAccessibleDescription(
    'Выберите требование.',
  );
  expect(screen.getByLabelText('Не позднее')).toHaveValue('');
  expect(screen.getByLabelText('Проверяемый поток')).toHaveValue('');
});

it('ручное подтверждение требует осмысленно заполненных полей и не отправляет срок', async () => {
  const user = userEvent.setup();
  const model = checkModel('R-07. Зал читает данные');
  const send = vi.fn();
  render(<CheckForm model={model} send={send} busy={false} />);
  await user.selectOptions(screen.getByLabelText('Способ проверки'), 'reading');
  await user.click(screen.getByRole('button', { name: /R-07/ }));
  await user.click(screen.getByRole('button', { name: /Зал читает данные/ }));
  await user.selectOptions(screen.getByLabelText('Проверяемый поток'), fixtureId('flow'));
  const action = screen.getByRole('button', { name: 'Подтвердить проверенную часть' });
  await user.type(screen.getByLabelText('Проверенная часть'), 'Получатель данных');
  await user.type(screen.getByLabelText('Основание подтверждения'), '  ');
  await user.click(action);
  expect(send).not.toHaveBeenCalled();
  await user.type(screen.getByLabelText('Основание подтверждения'), 'Сверил направление');
  await user.click(action);
  expect(send).toHaveBeenCalledExactlyOnceWith({
    kind: 'reading',
    scope: 'Получатель данных',
    reason: 'Сверил направление',
    revision: 1,
    requirement_id: fixtureId('req'),
    source_id: fixtureId('pin'),
    flow_id: fixtureId('flow'),
  });
});
