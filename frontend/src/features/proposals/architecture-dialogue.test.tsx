import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterEach, afterAll, beforeAll, it, expect } from 'vitest';
import { type ReactNode } from 'react';
import {
  proposalChoicesFixture,
  proposalFixture,
  proposalReceiptFixture,
  proposalProgressFixture,
} from '../../shared/api/resources/proposal-test-fixtures';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { createTaskScope, TaskContext } from '../../shared/api/scope/task-context';
import { DialogueRequest } from './architecture-dialogue';
import { ProposalDiscussion } from './proposal-discussion';
import { DialogueAdjustment } from './review/dialogue-adjustment';
import { DesignPreview } from './review/design-preview';
import { FirstComposition } from './review/first-composition';
import { ProposalActions } from './review/proposal-actions';
const base = { ...proposalChoicesFixture, analysis_digest: 'c'.repeat(64) };
const focus = {
  projection: 'data' as const,
  subject_id: fixtureId('flow'),
  expected_digest: base.base_digest,
  expected_version: 7,
  view_id: proposalFixture.view_id,
};
const path = '/api/tasks/:task/chats/:chat/proposal-choices';
const server = setupServer(http.get(path, () => HttpResponse.json(base)));
const scope = createTaskScope(proposalFixture.task_id);
beforeAll(() => server.listen());
afterEach(() => {
  server.resetHandlers();
  sessionStorage.clear();
});
afterAll(() => server.close());
function mount(
  node: ReactNode = <DialogueRequest focus={focus} chatId={proposalFixture.chat_id} />,
) {
  return render(
    <MemoryRouter>
      <TaskContext.Provider value={scope}>
        <QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>
      </TaskContext.Provider>
    </MemoryRouter>,
  );
}
it('blocks a stale snapshot including an otherwise valid explanation', async () => {
  server.use(http.get(path, () => HttpResponse.json({ ...base, base_version: 8 })));
  mount();
  const user = userEvent.setup();
  expect(await screen.findByRole('alert')).toHaveTextContent('Редакция устарела');
  await user.type(screen.getByRole('textbox'), 'Почему?');
  expect(screen.getByRole('button', { name: 'Объяснить без изменений' })).toBeDisabled();
});
it('blocks pending changes, then recovers the same command after reload and response loss', async () => {
  const requests: unknown[] = [];
  let resume!: () => void;
  const gate = new Promise<void>((resolve) => {
    resume = resolve;
  });
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      requests.push(await request.json());
      await gate;
      return requests.length === 1
        ? HttpResponse.error()
        : HttpResponse.json(proposalReceiptFixture());
    }),
  );
  const user = userEvent.setup();
  const page = mount();
  await user.type(screen.getByRole('textbox'), 'Правка');
  const go = screen.getByRole('button', { name: 'Подготовить правку' });
  expect(go).toBeDisabled();
  await user.click(screen.getByRole('checkbox'));
  await user.click(go);
  expect(await screen.findByText('Закрепляем редакцию и запрос…')).toBeVisible();
  expect(go).toBeDisabled();
  resume();
  await screen.findByRole('button', { name: 'Восстановить отправленный запрос' });
  page.unmount();
  mount();
  expect(screen.getByRole('textbox')).toHaveValue('Правка');
  await user.click(screen.getByRole('button', { name: 'Восстановить отправленный запрос' }));
  await waitFor(() => expect(requests).toHaveLength(2));
  expect(requests[0]).toMatchObject({
    ...focus,
    intent: 'change',
    analysis_digest: base.analysis_digest,
  });
  expect(requests[1]).toEqual(requests[0]);
});
it('requires a reason before an explicit rejection', async () => {
  const user = userEvent.setup();
  mount(
    <ProposalActions
      proposal={{
        ...proposalFixture,
        design_scope: 'architecture_dialogue',
        actions: ['accept', 'reject'],
      }}
      taskId={scope.taskId}
      progress={proposalProgressFixture()}
    />,
  );
  await user.click(screen.getByRole('button', { name: 'Отклонить' }));
  const reject = screen.getByRole('button', { name: 'Подтвердить отклонение' });
  await user.type(screen.getByLabelText('Причина отклонения'), 'Нет');
  expect(reject).toBeDisabled();
  await user.type(screen.getByLabelText('Причина отклонения'), ' чтения справочника');
  expect(reject).toBeEnabled();
});
it('previews returned data in the opposite direction to the call without accepting a draft', async () => {
  const user = userEvent.setup();
  const name = (key: string) => ({ a: 'Отчёты', b: 'Архив', data: 'Продажи' })[key] ?? key;
  const item = { key: 'read', name: 'Чтение', purpose: 'Сводка', refs: ['R1'] };
  render(
    <DesignPreview
      name={name}
      calls={[{ ...item, caller: 'a', target: 'b' }]}
      flows={[
        {
          ...item,
          key: 'return',
          source: 'b',
          target: 'a',
          data: ['data'],
          call: 'read',
          access: 'read',
        },
      ]}
    />,
  );
  expect(screen.getByRole('img', { name: /Предварительная схема потоков/ })).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Развернуть схему' }));
  expect(screen.getByRole('dialog')).toHaveTextContent('Продажи');
  await user.click(screen.getByRole('button', { name: 'Закрыть схему' }));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(screen.getByRole('listitem')).toHaveTextContent(/Архив.*Продажи.*Отчёты/);
  await user.click(screen.getByRole('button', { name: 'Системы и вызовы' }));
  expect(screen.getByRole('button', { name: 'Системы и вызовы' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  expect(screen.getByRole('img', { name: 'Предварительная схема вызовов' })).toBeVisible();
  expect(screen.getByRole('listitem')).toHaveTextContent(/Отчёты.*Чтение.*Архив/);
});

it('identifies the broken flow and its excluded endpoint before submission', async () => {
  const user = userEvent.setup();
  const item = { key: 'root', name: 'Проект', purpose: 'Назначение', refs: ['R1'] };
  const store = { ...item, key: 'store', name: 'Архив' };
  const flow = {
    ...item,
    key: 'save',
    name: 'Запись',
    source: 'root',
    target: 'store',
    data: ['root'],
    access: 'write' as const,
    call: null,
  };
  mount(
    <FirstComposition
      editing
      edit={() => undefined}
      proposal={{
        ...proposalFixture,
        requirement: {
          digest: base.analysis_digest,
          run_id: fixtureId('run'),
          namespace: fixtureId('ns'),
          title: 'Анализ',
          cycle: 1,
          resume_version: 1,
        },
      }}
      review={{
        selection: null,
        edited: [],
        author_id: fixtureId('actor'),
        design: {
          tag: 'propose_initial_architecture',
          system: item,
          participants: [
            { ...store, origin: 'proposed_new', kind: 'component', existence_quote: null },
          ],
          flows: [flow],
          calls: [],
          datasets: [],
          constraints: [],
          assumptions: [],
          unknowns: [],
          rationale: 'Выбор',
          exclusions: 'Нет',
          alternative: 'Другой',
          consequences: 'Цена',
        },
      }}
    />,
  );
  await user.click(screen.getByLabelText('Включить Архив'));
  await user.click(screen.getByRole('button', { name: 'Проверить выбранный состав' }));
  expect(screen.getByRole('alert')).toHaveTextContent('«Запись» требует «Архив»');
});

function mountAdjustment() {
  const requests: unknown[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      requests.push(await request.json());
      return HttpResponse.json(proposalReceiptFixture());
    }),
  );
  const user = userEvent.setup();
  const item = {
    key: 'flow',
    name: 'Передача',
    purpose: 'Отправка',
    included: true,
    kind: 'flow' as const,
    transient: true,
    data: ['booking'],
    refs: ['R1'],
  };
  const digest = 'f'.repeat(64);
  mount(
    <DialogueAdjustment
      editing
      edit={() => undefined}
      proposal={{
        ...proposalFixture,
        design_scope: 'architecture_dialogue',
        data_subject_id: focus.subject_id,
        review_digest: digest,
        requirement: {
          digest: base.analysis_digest,
          run_id: fixtureId('run'),
          namespace: fixtureId('ns'),
          title: 'Анализ',
          cycle: 1,
          resume_version: 1,
        },
      }}
      plan={{
        items: [item, { ...item, key: 'skip', name: 'Черновик', included: false }],
        datasets: [{ key: 'booking', label: 'Бронь' }],
        grounds: [
          { key: 'R1', label: 'Правило обмена' },
          { key: 'R2', label: 'Срок передачи' },
        ],
        rationale: 'Выбор',
        alternative: 'Второй вариант',
        consequences: 'Стоимость',
        unknowns: [],
        assumptions: [],
      }}
    />,
  );
  return { user, requests, item, digest };
}

it('checks the grounds and submits a manual child of the reviewed proposal', async () => {
  const { user, requests, item, digest } = mountAdjustment();
  await user.click(screen.getByText('Связанные основания · Передача'));
  const rule = screen.getByRole('checkbox', { name: 'Правило обмена' });
  await user.click(rule);
  const check = screen.getByRole('button', { name: 'Проверить мой вариант' });
  await user.click(check);
  expect(screen.getByRole('alert')).toHaveTextContent('хотя бы одно основание');
  expect(requests).toHaveLength(0);
  await user.click(rule);
  await user.click(screen.getByText('Передаваемые данные · Передача'));
  await user.type(screen.getByLabelText('Отдельное сообщение · Передача'), 'Резерв');
  await user.click(check);
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0]).toMatchObject({
    parent_proposal_id: proposalFixture.proposal_id,
    subject_id: focus.subject_id,
    adjustment: {
      review_digest: digest,
      edits: [{ key: item.key, refs: ['R1'], message: 'Резерв' }],
    },
  });
});

it('keeps edited fields across exclusion and submits only enabled lines', async () => {
  const { user, requests } = mountAdjustment();
  const include = screen.getByRole('checkbox', { name: 'Поток · Передача' });
  const purpose = () => screen.getByLabelText('Назначение · Передача');
  await user.clear(purpose());
  await user.type(purpose(), 'Выдача');
  await user.click(screen.getByText('Связанные основания · Передача'));
  await user.click(screen.getByRole('checkbox', { name: 'Срок передачи' }));
  await user.click(screen.getByText('Передаваемые данные · Передача'));
  await user.type(screen.getByLabelText('Отдельное сообщение · Передача'), 'Ответ');
  await user.click(include);
  expect(screen.queryByRole('textbox', { name: 'Назначение · Передача' })).toBeNull();
  await user.click(include);
  expect(purpose()).toHaveValue('Выдача');
  await user.click(screen.getByRole('button', { name: 'Проверить мой вариант' }));
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0]).toMatchObject({
    adjustment: {
      edits: [{ key: 'flow', purpose: 'Выдача', refs: ['R1', 'R2'], message: 'Ответ' }],
    },
  });
});

it('restores only the unsent text of this discussion, subject and pinned revision', async () => {
  const user = userEvent.setup();
  const page = mount();
  await user.type(screen.getByRole('textbox'), 'Сверить окно');
  await user.click(screen.getByRole('checkbox'));
  page.unmount();
  const other = mount(
    <DialogueRequest
      focus={{ ...focus, expected_digest: 'a'.repeat(64) }}
      chatId={proposalFixture.chat_id}
    />,
  );
  expect(screen.getByRole('textbox')).toHaveValue('');
  other.unmount();
  mount();
  expect(screen.getByRole('textbox')).toHaveValue('Сверить окно');
  expect(screen.getByRole('checkbox')).not.toBeChecked();
});

it('selects a created discussion even when the initial empty list is still loading', async () => {
  const chat = {
    id: proposalFixture.chat_id,
    task_id: scope.taskId,
    created_at: proposalFixture.created_at,
    title: 'Проверка потока',
  };
  const url = '/api/tasks/:task/chats';
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  let reads = 0;
  server.use(
    http.get(url, async () => {
      if (++reads > 1) return HttpResponse.json([chat]);
      await gate;
      return HttpResponse.json([]);
    }),
    http.post(url, () => HttpResponse.json(chat, { status: 201 })),
  );
  const user = userEvent.setup();
  mount(<ProposalDiscussion />);
  const create = screen.getByRole('button', { name: 'Новое обсуждение проектирования' });
  try {
    await waitFor(() => expect(reads).toBe(1));
    await user.click(create);
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: 'Обсуждение для предложения' })).toHaveValue(
        chat.id,
      ),
    );
  } finally {
    release();
  }
  await waitFor(() => expect(create).toBeEnabled());
  expect(screen.getByRole('combobox', { name: 'Обсуждение для предложения' })).toHaveValue(chat.id);
});
