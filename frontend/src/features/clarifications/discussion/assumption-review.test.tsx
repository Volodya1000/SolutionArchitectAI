import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import type { ReviewCommand, ReviewEvent } from '../../../shared/api/resources/answer-review';
import { fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../../shared/storage/session-storage';
import { AssumptionActions, AssumptionDetails } from './assumption-review';

const proposal: Extract<ReviewEvent, { kind: 'assumption' }> = {
  kind: 'assumption',
  purpose: 'accept',
  proposal_id: fixtureId('assumption'),
  operation_id: fixtureId('prepare'),
  previous_id: null,
  message_ids: [fixtureId('reply')],
  author: 'Архитектор',
  author_id: fixtureId('author'),
  created_at: '2026-12-15T00:00:00Z',
  version: 1,
  model: 'fake',
  origin: 'model',
  decision_id: null,
  expected_revision: null,
  reason: 'Выбрана область',
  content: {
    text: 'AD только локально',
    basis: 'Предложение архитектора',
    scope: 'Локальная сеть',
    open_remainder: 'Как входить в облаке?',
    assumption: {
      responsible: 'Иван',
      verification_condition: 'Проверить пилот',
      consequences: 'Задержка входа',
      mitigation: 'Пилот до запуска',
    },
  },
};
const submit = vi.fn<(command: ReviewCommand) => void>();
afterEach(() => {
  sessionStore.clear();
  submit.mockClear();
});
function content(current = true, selected = true) {
  return (
    <AssumptionActions
      chatId={fixtureId('chat')}
      proposal={proposal}
      current={current}
      selected={selected}
      canSubmit={true}
      submit={submit}
    />
  );
}

it('shows the exact scope, owner, verification, consequences and unresolved part before acceptance', async () => {
  render(
    <>
      <AssumptionDetails proposal={proposal} />
      {content()}
    </>,
  );
  for (const text of [
    'AD только локально',
    'Локальная сеть',
    'Иван',
    'Проверить пилот',
    'Задержка входа',
    'Пилот до запуска',
    'Как входить в облаке?',
  ])
    expect(screen.getByText(text, { exact: true })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Принять как рабочее допущение' }));
  expect(submit).toHaveBeenCalledOnce();
  const command = submit.mock.calls[0]![0];
  expect(command.action).toBe('apply');
  expect(command.operation_id).toMatch(/^[0-9a-f-]{36}$/);
  expect(command).toMatchObject({ proposal_id: proposal.proposal_id, expected_version: 1 });
});

it('keeps every locally edited field during generation, conflict, remote replacement and remount', async () => {
  const view = render(content());
  await userEvent.click(screen.getByRole('button', { name: 'Исправить' }));
  const scope = screen.getByLabelText('Условия и границы применимости');
  await userEvent.clear(scope);
  await userEvent.type(scope, 'Только офис, облако остаётся открытым');
  await userEvent.clear(screen.getByLabelText('Ответственный'));
  await userEvent.type(screen.getByLabelText('Ответственный'), 'Мария');
  await userEvent.click(screen.getByRole('button', { name: 'Создать новую редакцию' }));
  const command = submit.mock.calls[0]![0];
  if (command.action !== 'refine_assumption') throw new Error('Expected an assumption revision');
  expect(command.content.scope).toBe('Только офис, облако остаётся открытым');
  expect(command.content.assumption.responsible).toBe('Мария');
  view.rerender(content(false, false));
  expect(scope).toHaveValue('Только офис, облако остаётся открытым');
  expect(scope).toHaveAttribute('readonly');
  expect(screen.getByRole('button', { name: 'Создать новую редакцию' })).toBeDisabled();
  view.unmount();
  render(content(false, false));
  expect(screen.getByLabelText('Условия и границы применимости')).toHaveValue(
    'Только офис, облако остаётся открытым',
  );
  expect(screen.getByLabelText('Ответственный')).toHaveValue('Мария');
});

it('stores a substantive rejection reason without an apply command', async () => {
  const view = render(content());
  await userEvent.click(screen.getByRole('button', { name: 'Отклонить предложение' }));
  await userEvent.type(
    screen.getByLabelText('Причина пересмотра или отказа'),
    'Нужен облачный вариант',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Подтвердить отказ' }));
  expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({ action: 'reject', reason: 'Нужен облачный вариант' }),
  );
  view.unmount();
  render(content());
  expect(screen.getByLabelText('Причина пересмотра или отказа')).toHaveValue(
    'Нужен облачный вариант',
  );
});

it('cancels a verification proposal separately from recording a refutation', async () => {
  const verification: Extract<ReviewEvent, { kind: 'verification' }> = {
    ...proposal,
    kind: 'verification',
    decision_id: fixtureId('decision'),
    expected_revision: 3,
    content: { resolution: 'reject', evidence: 'Пилот не прошёл' },
  };
  render(
    <AssumptionActions
      chatId={fixtureId('chat')}
      proposal={verification}
      current={true}
      selected={true}
      canSubmit={true}
      submit={submit}
    />,
  );
  expect(screen.getByRole('button', { name: 'Зафиксировать опровержение' })).toBeEnabled();
  await userEvent.click(screen.getByRole('button', { name: 'Отменить предложение о проверке' }));
  await userEvent.type(screen.getByLabelText('Причина пересмотра или отказа'), 'Проверим повторно');
  await userEvent.click(screen.getByRole('button', { name: 'Подтвердить отказ' }));
  expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({ action: 'reject', reason: 'Проверим повторно' }),
  );
});

it('preserves separate rejection and revision reasons through cancel, reopen and remount', async () => {
  const view = render(content());
  await userEvent.click(screen.getByRole('button', { name: 'Отклонить предложение' }));
  await userEvent.type(screen.getByLabelText('Причина пересмотра или отказа'), 'Нужны замеры');
  await userEvent.click(screen.getByRole('button', { name: 'Отмена' }));
  await userEvent.click(screen.getByRole('button', { name: 'Исправить' }));
  const reason = screen.getByLabelText('Причина пересмотра или отказа');
  expect(reason).toHaveValue('Выбрана область');
  await userEvent.clear(reason);
  await userEvent.type(reason, 'Сужена область');
  await userEvent.click(screen.getByRole('button', { name: 'Отмена' }));
  await userEvent.click(screen.getByRole('button', { name: 'Отклонить предложение' }));
  expect(screen.getByLabelText('Причина пересмотра или отказа')).toHaveValue('Нужны замеры');
  view.unmount();
  render(content());
  expect(screen.getByLabelText('Причина пересмотра или отказа')).toHaveValue('Нужны замеры');
  await userEvent.click(screen.getByRole('button', { name: 'Отмена' }));
  await userEvent.click(screen.getByRole('button', { name: 'Исправить' }));
  expect(screen.getByLabelText('Причина пересмотра или отказа')).toHaveValue('Сужена область');
  expect(submit).not.toHaveBeenCalled();
});

it('shows retention and preserves its identity when editing, with an explicit choice to create a new question', async () => {
  const retained: Extract<ReviewEvent, { kind: 'assumption' }> = {
    ...proposal,
    purpose: 'replace',
    decision_id: fixtureId('decision'),
    expected_revision: 2,
    content: {
      ...proposal.content,
      open_remainder: null,
      remainder: {
        kind: 'retain',
        question_id: fixtureId('cloud-question'),
        expected_revision: 3,
        text: 'Как проверять облачный вход?',
      },
    },
  };
  const view = render(
    <>
      <AssumptionDetails proposal={retained} />
      <AssumptionActions
        chatId={fixtureId('chat')}
        proposal={retained}
        current
        selected
        canSubmit
        submit={submit}
      />
    </>,
  );
  expect(screen.getByText('Существующий открытый вопрос · редакция 3')).toBeVisible();
  expect(screen.getByText('Как проверять облачный вход?', { exact: true })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Исправить' }));
  await userEvent.clear(screen.getByLabelText('Что останется открытым'));
  await userEvent.type(
    screen.getByLabelText('Что останется открытым'),
    'Каким будет облачный вход?',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Создать новую редакцию' }));
  const kept = submit.mock.calls[0]![0];
  if (kept.action !== 'refine_assumption') throw new Error('Expected an assumption revision');
  expect(kept.content.open_remainder).toBeNull();
  expect(kept.content.remainder).toEqual({
    kind: 'retain',
    question_id: fixtureId('cloud-question'),
    expected_revision: 3,
    text: 'Каким будет облачный вход?',
  });
  view.unmount();
  render(
    <AssumptionActions
      chatId={fixtureId('chat')}
      proposal={retained}
      current
      selected
      canSubmit
      submit={submit}
    />,
  );
  expect(screen.getByLabelText('Что останется открытым')).toHaveValue('Каким будет облачный вход?');
  await userEvent.click(
    screen.getByRole('checkbox', {
      name: 'Создать отдельный новый вопрос; прежний остаток останется открытым',
    }),
  );
  await userEvent.click(screen.getByRole('button', { name: 'Создать новую редакцию' }));
  const created = submit.mock.calls[1]![0];
  if (created.action !== 'refine_assumption') throw new Error('Expected an assumption revision');
  expect(created.content.open_remainder).toBeNull();
  expect(created.content.remainder).toEqual({ kind: 'new', text: 'Каким будет облачный вход?' });
});
