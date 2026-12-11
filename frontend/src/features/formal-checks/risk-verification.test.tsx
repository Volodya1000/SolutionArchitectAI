import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { createTaskScope, TaskContext } from '../../shared/api/scope/task-context';
import { sessionStore } from '../../shared/storage/session-storage';
import {
  formalEvidence,
  formalJournal,
  formalSource,
  formalTaskId,
  protocolEvidence,
  riskVerification,
} from '../../shared/api/resources/formal-check-test-fixtures';
import { RiskVerificationForm } from './risk-verification-form';

const version = {
  file_id: protocolEvidence.pin.document_id,
  version_id: protocolEvidence.pin.version_id,
  task_id: formalTaskId,
  sha256: protocolEvidence.pin.sha256,
  mime_type: 'text/markdown',
  size: 400,
  original_name: 'учебный-протокол.md',
  uploaded_at: '2026-12-11T14:00:00Z',
  storage_key: 'protocol.md',
};
const server = setupServer(
  http.get('/api/tasks/:task/documents', () =>
    HttpResponse.json([
      {
        file_id: version.file_id,
        task_id: formalTaskId,
        name: version.original_name,
        created_at: version.uploaded_at,
        latest_version: version,
      },
    ]),
  ),
  http.get('/api/tasks/:task/documents/:file/versions', () => HttpResponse.json([version])),
  http.get('/api/tasks/:task/architecture-checks/evidence-sources', ({ request }) => {
    expect(new URL(request.url).searchParams.get('version_id')).toBe(version.version_id);
    return HttpResponse.json([protocolEvidence]);
  }),
);
beforeAll(() => {
  server.listen({ onUnhandledFrame: 'error' });
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.setAttribute('open', '');
    },
  });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.removeAttribute('open');
      fireEvent(this, new Event('close'));
    },
  });
});
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});
afterAll(() => server.close());

function show() {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <TaskContext value={createTaskScope(formalTaskId)}>
        <MemoryRouter>
          <RiskVerificationForm
            journal={formalJournal}
            risk={formalJournal.risks[0]!}
            close={() => undefined}
            refresh={() => Promise.resolve()}
          />
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
}

it('requires an explicit uploaded protocol pin and sends risk verification separately from requirement coverage', async () => {
  const commands: Record<string, unknown>[] = [];
  server.use(
    http.post('/api/tasks/:task/architecture-checks/risk-verifications', async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      commands.push(body);
      return HttpResponse.json({ ...riskVerification, operation_id: body['operation_id'] });
    }),
  );
  show();
  const dialog = screen.getByRole('dialog');
  const save = within(dialog).getByRole('button', { name: 'Сохранить проверку допущения' });
  await userEvent.type(
    within(dialog).getByRole('textbox', { name: 'Основание подтверждения' }),
    riskVerification.evidence.basis,
  );
  await userEvent.click(within(dialog).getByRole('checkbox', { name: /Связь · Получение сводки/ }));
  await userEvent.click(within(dialog).getByRole('checkbox', { name: /учебный-brd.md/ }));
  await userEvent.click(
    within(dialog).getByRole('checkbox', { name: /Подтверждаю проверку этого допущения/ }),
  );
  expect(save).toBeDisabled();
  await chooseProtocol(dialog);
  await userEvent.click(
    await within(dialog).findByRole('checkbox', { name: /учебный-протокол.md/ }),
  );
  expect(save).toBeDisabled();
  await userEvent.click(
    within(dialog).getByRole('checkbox', { name: /Подтверждаю проверку этого допущения/ }),
  );
  await userEvent.click(save);
  await waitFor(() => expect(commands).toHaveLength(1));
  expect(commands).toEqual([
    expect.objectContaining({
      source: formalSource,
      risk: riskVerification.risk,
      evidence: {
        subjects: [
          { kind: 'relationship', id: riskVerification.evidence.subjects[0]!.id, revision: 4 },
        ],
        basis: riskVerification.evidence.basis,
        source_pins: [protocolEvidence.pin],
      },
      confirm_verification: true,
    }),
  ]);
  expect(commands[0]).not.toHaveProperty('actor_id');
  expect(commands[0]).not.toHaveProperty('resolution');
  expect(
    await within(dialog).findByText(/Проверка допущения сохранена · Архитектор проверки допущения/),
  ).toBeVisible();
});

it('preserves the evidence draft and original command for an uncertain verification instead of changing its pins on retry', async () => {
  const commands: Record<string, unknown>[] = [];
  server.use(
    http.post('/api/tasks/:task/architecture-checks/risk-verifications', async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      commands.push(body);
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json({ ...riskVerification, operation_id: body['operation_id'] });
    }),
  );
  show();
  const dialog = screen.getByRole('dialog');
  await chooseProtocol(dialog);
  await userEvent.click(
    await within(dialog).findByRole('checkbox', { name: /учебный-протокол.md/ }),
  );
  await userEvent.click(within(dialog).getByRole('checkbox', { name: /Связь · Получение сводки/ }));
  await userEvent.type(
    within(dialog).getByRole('textbox', { name: 'Основание подтверждения' }),
    'Сохранённый учебный протокол и предметная область.',
  );
  await userEvent.click(within(dialog).getByRole('checkbox', { name: /Подтверждаю проверку/ }));
  await userEvent.click(
    within(dialog).getByRole('button', { name: 'Сохранить проверку допущения' }),
  );
  await userEvent.click(
    await within(dialog).findByRole('button', { name: 'Проверить / повторить команду' }),
  );
  await waitFor(() => expect(commands).toHaveLength(2));
  expect(commands[1]).toEqual(commands[0]);
  expect(within(dialog).getByRole('textbox', { name: 'Основание подтверждения' })).toHaveValue(
    'Сохранённый учебный протокол и предметная область.',
  );
});

it('keeps source identity technical values out of the protocol selection labels', () => {
  show();
  const dialog = screen.getByRole('dialog');
  expect(within(dialog).queryByText(formalEvidence.pin.sha256)).not.toBeInTheDocument();
  expect(within(dialog).getByRole('link', { name: 'Открыть документы задачи' })).toHaveAttribute(
    'href',
    `/tasks/${formalTaskId}/documents`,
  );
});

async function chooseProtocol(dialog: HTMLElement) {
  const document = within(dialog).getByRole('combobox', { name: 'Документ с основанием' });
  await within(document).findByRole('option', { name: 'учебный-протокол.md' });
  await userEvent.selectOptions(document, version.file_id);
  const versions = within(dialog).getByRole('combobox', { name: 'Версия протокола' });
  await within(versions).findByRole('option', { name: /учебный-протокол.md · версия/ });
  await userEvent.selectOptions(versions, version.version_id);
}
