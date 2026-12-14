import { expect, it } from 'vitest';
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
it.each(['B · Переговорные', 'C · Выдача оборудования'])(
  '%s — правило и подтверждение не выбраны',
  async (name) => {
    const model = zArchitectureModel.parse({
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
    render(
      <CheckForm
        model={model}
        send={() => {
          throw Error('Unexpected submission');
        }}
        busy={false}
      />,
    );
    expect(screen.getByRole('combobox', { name: 'Требование' })).toHaveValue('');
    expect(screen.getByLabelText('Проверяемый поток')).toHaveValue('');
    expect(screen.getByLabelText('Не позднее')).toHaveValue('');
    expect(screen.getByRole('button', { name: 'Подтвердить привязку и проверить' })).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText('Способ проверки'), 'reading');
    expect(screen.getByLabelText('Проверяемый поток')).toHaveValue('');
    expect(screen.getByRole('button', { name: 'Подтвердить проверенную часть' })).toBeDisabled();
  },
);
