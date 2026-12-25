import { expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {
  zArchitectureModel,
  zCheckRecord,
  zRequestMeasurementOutput,
  zTimeoutPlan,
} from '../../shared/api/generated/zod.gen';
import { fixtureHash, fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { summary } from '../../shared/api/queries/checks';
import type { Journal, Report } from '../../shared/api/resources/checks';
import { CheckForm } from './check-form';
import { CheckHistory } from './checks';
import { ReportCard } from './report';

const plan = zTimeoutPlan.parse({
  schema_version: 'request-timeout/1',
  task_id: fixtureId('task'),
  requirement_id: fixtureId('requirement'),
  revision: 2,
  source_id: fixtureId('source'),
  version_id: fixtureId('version'),
  document_sha256: fixtureHash('document'),
  quote: 'Сервис → Каталог: тайм-аут запроса не более 3 секунд.',
  flow_id: fixtureId('flow'),
  interaction_id: fixtureId('call'),
  caller_id: fixtureId('caller'),
  receiver_id: fixtureId('receiver'),
  caller: 'Сервис',
  receiver: 'Каталог',
  dependency_digest: fixtureHash('contract'),
  limit_ms: 3000,
});
const source = {
  id: plan.source_id,
  document_id: fixtureId('document'),
  version_id: plan.version_id,
  sha256: plan.document_sha256,
  path: '',
  section: '',
  quote: plan.quote,
  evidence_status: 'verified',
};
const declaration = {
  kind: 'timeout',
  requirement_id: plan.requirement_id,
  revision: plan.revision,
  source_id: plan.source_id,
  flow_id: plan.flow_id,
};
const sample = zRequestMeasurementOutput.parse({
  plan,
  environment: 'loopback',
  method: 'GET',
  timeout_ms: 3000,
  measured_at: '2026-01-02T10:00:00Z',
  clock: 'monotonic',
  elapsed_us: 245123,
  simulated_delay_ms: 200,
  run_id: fixtureId('run'),
  result: { kind: 'response', status_code: 204 },
});
function entry(measured = false): Report {
  return zCheckRecord.parse({
    command: {
      task_id: plan.task_id,
      operation_id: measured ? sample.run_id : fixtureId('plan'),
      draft: { kind: 'draft', version: 3, digest: fixtureHash('draft') },
      declaration: { ...declaration, measurement: measured ? sample : null },
    },
    access: 'read',
    actual: null,
    author: 'Архитектор',
    actor_id: fixtureId('architect'),
    verified: true,
    created_at: '2026-01-02T10:01:00Z',
    requirement: plan.quote,
    source,
    flow: 'Расписание · Каталог → Сервис',
    dependency_digest: plan.dependency_digest,
    validator: plan.schema_version,
    outcome: measured ? 'passed' : 'not_run',
    timeout_plan: plan,
  });
}

function catalogue() {
  const common = {
    alias: null,
    approval: {},
    quality: {},
    provenance: { kind: 'manual', author: 'User' },
  };
  const component = {
    ...common,
    kind: 'component',
    platform_id: null,
    storage_id: null,
    owner_id: null,
  };
  const semantics = { access_mode: 'read', interface_id: null, interaction_id: null };
  return zArchitectureModel.parse({
    name: 'Музей',
    workspace_id: fixtureId('workspace'),
    analysis: null,
    scope: null,
    check_report: { approval: {} },
    requirements: [
      {
        id: plan.requirement_id,
        revision: plan.revision,
        category: 'non_functional',
        code: 'N-01',
        original_text: plan.quote,
        normalized_text: plan.quote,
        coverage: {},
        status: 'accepted',
        evidence: [source],
      },
    ],
    objects: [
      { ...component, id: plan.caller_id, name: plan.caller },
      { ...component, id: plan.receiver_id, name: plan.receiver },
    ],
    relationships: [
      {
        ...common,
        kind: 'data_flow',
        name: 'Расписание',
        id: plan.flow_id,
        source_id: plan.receiver_id,
        target_id: plan.caller_id,
        semantics: { ...semantics, interaction_id: plan.interaction_id },
      },
      {
        ...common,
        kind: 'interaction',
        name: 'Запрос',
        id: plan.interaction_id,
        source_id: plan.caller_id,
        target_id: plan.receiver_id,
        semantics,
      },
      {
        ...common,
        kind: 'data_flow',
        name: 'Без вызова',
        id: fixtureId('other'),
        source_id: plan.caller_id,
        target_id: plan.receiver_id,
        semantics,
      },
    ],
  });
}

it('показывает направление вызова отдельно от возврата данных и готовит только план', async () => {
  const user = userEvent.setup();
  const send = vi.fn();
  render(<CheckForm model={catalogue()} send={send} busy={false} />);
  await user.selectOptions(screen.getByLabelText('Способ проверки'), 'timeout');
  expect(screen.queryByLabelText('Не позднее')).not.toBeInTheDocument();
  expect(screen.queryByRole('option', { name: /Без вызова/ })).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: /N-01/ }));
  await user.click(screen.getByRole('button', { name: /Фрагмент/ }));
  await user.selectOptions(screen.getByLabelText('Проверяемый поток'), plan.flow_id);
  expect(screen.getByText('Вызов · Сервис → Каталог')).toBeVisible();
  expect(screen.getByRole('option', { name: /Каталог → Сервис/ })).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Подготовить план замера' }));
  expect(send).toHaveBeenCalledExactlyOnceWith(declaration);
});

it('отделяет старую версию того же документа при выборе цитаты для нового замера', async () => {
  const user = userEvent.setup();
  const model = catalogue();
  const requirement = model.requirements[0]!;
  const current = { ...source, original_name: 'BRD-v2.md' };
  const old = {
    ...current,
    id: fixtureId('old-source'),
    version_id: fixtureId('old-version'),
    original_name: 'BRD-v1.md',
    quote: 'Сервис → Каталог: тайм-аут запроса не более 5 секунд.',
  };
  const combined = zArchitectureModel.parse({
    ...model,
    analysis: {
      history_id: null,
      run_id: fixtureId('run'),
      completed_at: null,
      cycle: 0,
      resume_version: 0,
      digest: fixtureHash('analysis'),
      requirement_refs: [{ id: requirement.id, revision: requirement.revision }],
      sources: [current],
    },
    requirements: [
      { ...requirement, id: fixtureId('old-rule'), evidence: [old] },
      { ...requirement, evidence: [old, current] },
    ],
  });
  render(<CheckForm model={combined} send={vi.fn()} busy={false} />);
  await user.selectOptions(screen.getByLabelText('Способ проверки'), 'timeout');
  expect(screen.queryByRole('button', { name: /BRD-v1/ })).toBeNull();
  expect(screen.getByText(/Цитаты прежних версий/)).toBeVisible();
  await user.click(screen.getByRole('button', { name: /N-01.*BRD-v2/ }));
  expect(screen.queryByRole('button', { name: /BRD-v1/ })).toBeNull();
  expect(screen.getByRole('button', { name: /BRD-v2/ })).toBeEnabled();
});

it('различает направление запроса и поток данных в истории замеров', async () => {
  const user = userEvent.setup();
  const measured = entry(true);
  const journal: Journal = {
    version: 3,
    draft: measured.command.draft,
    history: [measured, entry()],
    current_ids: [measured.command.operation_id],
    risks: [],
    issues: [],
  };
  const pick = vi.fn();
  render(<CheckHistory journal={journal} pick={pick} />);
  const request = 'Вызов · Сервис → Каталог · тайм-аут 3000 мс';
  const flow = 'Поток данных · Расписание · Каталог → Сервис';
  const sampleRow = screen.getByRole('button', { name: /Учебный замер/ });
  const planRow = screen.getByRole('button', { name: /План замера/ });
  for (const row of [sampleRow, planRow]) {
    expect(row).toHaveTextContent(request);
    expect(row).toHaveTextContent(flow);
  }
  await user.click(sampleRow);
  expect(pick).toHaveBeenCalledExactlyOnceWith(measured.command.operation_id);
});

it('показывает пустой план и отправляет замер только после сверки файла', async () => {
  const user = userEvent.setup();
  const send = vi.fn();
  render(<ReportCard entry={entry()} model={null} current send={send} busy={false} />);
  expect(
    screen.getByRole('heading', { name: 'Поток данных · Расписание · Каталог → Сервис' }),
  ).toBeVisible();
  expect(screen.getByText(/Замер отсутствует/)).toBeVisible();
  expect(screen.getByRole('button', { name: 'Скачать план JSON' })).toBeEnabled();
  const save = screen.getByRole('button', { name: 'Сохранить замер' });
  expect(save).toBeDisabled();
  await user.upload(screen.getByLabelText('Результат замера JSON'), jsonFile(sample));
  expect(await screen.findByText(/245,123 мс/)).toBeVisible();
  expect(screen.getByText(/HTTP 204/)).toBeVisible();
  expect(send).not.toHaveBeenCalled();
  await user.click(save);
  expect(send).toHaveBeenCalledExactlyOnceWith({ ...declaration, measurement: sample });
});

function jsonFile(value: unknown) {
  return new File([JSON.stringify(value)], 'result.json', { type: 'application/json' });
}

it.each([
  ['другой BRD', { ...sample, plan: { ...plan, version_id: fixtureId('new') } }],
  ['обратный вызов', { ...sample, plan: { ...plan, receiver_id: plan.caller_id } }],
  ['ручной вывод', { ...sample, passed: true }],
  ['неполный результат', { ...sample, result: { kind: 'response' } }],
  ['неверный порог', { ...sample, timeout_ms: 5000 }],
])('не принимает файл с ошибкой «%s»', async (_name, value) => {
  const user = userEvent.setup();
  render(<ReportCard entry={entry()} model={null} current send={vi.fn()} busy={false} />);
  await user.upload(screen.getByLabelText('Результат замера JSON'), jsonFile(value));
  expect(await screen.findByRole('alert')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Сохранить замер' })).toBeDisabled();
});

it('подписывает учебный результат и не позволяет импорт в устаревшую запись', () => {
  const measured = entry(true);
  render(<ReportCard entry={measured} current={false} model={null} send={vi.fn()} busy={false} />);
  expect(screen.getByRole('heading', { name: /Учебный замер/ })).toBeVisible();
  expect(screen.getByText(/Устарело/)).toBeVisible();
  expect(screen.getByText(/245,123 мс/)).toBeVisible();
  expect(screen.queryByLabelText('Результат замера JSON')).not.toBeInTheDocument();
  const journal: Journal = {
    version: 3,
    draft: measured.command.draft,
    history: [measured],
    current_ids: [measured.command.operation_id],
    risks: [],
    issues: [],
  };
  expect(summary(journal)).toContain('Учебный замер');
  expect(summary({ ...journal, current_ids: [] })).toBe('Сроки не проверены');
});

it('новый план не скрывает измеренное превышение того же лимита', () => {
  const measured = entry(true);
  const delayed: Report = { ...measured, outcome: 'violation' };
  const prepared = entry();
  const journal: Journal = {
    version: 3,
    draft: measured.command.draft,
    history: [prepared, delayed],
    current_ids: [prepared.command.operation_id, delayed.command.operation_id],
    risks: [],
    issues: [],
  };
  expect(summary(journal)).toContain('ответ не получен в срок');
});

it('из сравнения часов можно перейти к замеру без потери выбранной цитаты', async () => {
  const user = userEvent.setup();
  const send = vi.fn();
  render(<CheckForm model={catalogue()} send={send} busy={false} />);
  await user.click(screen.getByRole('button', { name: /N-01/ }));
  await user.click(screen.getByRole('button', { name: /Фрагмент/ }));
  await user.selectOptions(screen.getByLabelText('Проверяемый поток'), plan.flow_id);
  expect(screen.getByRole('button', { name: 'Подтвердить привязку и проверить' })).toBeDisabled();
  await user.click(screen.getByRole('button', { name: 'Перейти к замеру вызова' }));
  expect(screen.getByLabelText('Проверяемый поток')).toHaveValue(plan.flow_id);
  expect(screen.getByRole('button', { name: 'Подготовить план замера' })).toBeEnabled();
  expect(send).not.toHaveBeenCalled();
});

it('показывает исходную цитату один раз и раскрывает импорт следующего замера по запросу', async () => {
  const user = userEvent.setup();
  render(<ReportCard entry={entry(true)} model={null} current send={vi.fn()} busy={false} />);
  expect(screen.getAllByText(plan.quote)).toHaveLength(1);
  expect(screen.getByRole('blockquote')).toHaveTextContent(plan.quote);
  const repeat = screen.getByRole('group', { name: 'Повторный замер' });
  expect(repeat).not.toHaveAttribute('open');
  expect(screen.getByText('Скачать план JSON')).not.toBeVisible();
  await user.click(screen.getByText('Повторить замер'));
  expect(repeat).toHaveAttribute('open');
  expect(screen.getByRole('button', { name: 'Скачать план JSON' })).toBeVisible();
  expect(screen.getByRole('button', { name: 'Выбрать результат JSON' })).toBeEnabled();
});

it('возвращается к замеру вызова после перезагрузки его карточки', () => {
  render(<CheckForm model={catalogue()} previous={entry(true)} send={vi.fn()} busy={false} />);
  expect(screen.getByLabelText('Способ проверки')).toHaveValue('timeout');
  expect(screen.queryByLabelText('Не позднее')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Проверяемый поток')).toHaveValue(plan.flow_id);
});

it('успешный учебный замер не скрывает превышение лимита на стенде', () => {
  const measured = entry(true);
  const live = zCheckRecord.parse({
    ...measured,
    command: {
      ...measured.command,
      operation_id: fixtureId('slow'),
      declaration: {
        ...declaration,
        measurement: {
          ...sample,
          run_id: fixtureId('slow'),
          environment: 'integration',
          simulated_delay_ms: null,
          elapsed_us: 3_100_000,
        },
      },
    },
    outcome: 'violation',
  });
  const journal: Journal = {
    version: 3,
    draft: measured.command.draft,
    history: [measured, live],
    current_ids: [measured.command.operation_id, live.command.operation_id],
    risks: [],
    issues: [],
  };
  expect(summary(journal)).toBe('Замер на стенде · ответ не получен в срок');
});
