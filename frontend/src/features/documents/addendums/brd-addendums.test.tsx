import { defaultTaskId } from '../../../shared/api/scope/task-address';
import { addendumCommandKey, clearAddendumCommand, readAddendumCommand } from './addendum-command';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import {
  savedAddendumCommandSchema,
  type AddendumBasis,
  type BrdAddendum,
  type SaveBrdAddendum,
} from '../../../shared/api/resources/brd-addendums';
import { fixtureHash, fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { BrdAddendums } from './brd-addendums';

const versionId = fixtureId('version');
const basis: AddendumBasis = {
  decision: {
    operation_id: fixtureId('answer-operation'),
    run_id: fixtureId('run'),
    question_id: fixtureId('question'),
    question_revision: 1,
    decision_id: fixtureId('decision'),
    kind: 'answer',
    text: 'Хранить 45 дней.',
    basis: 'Политика архитектора',
    author_id: fixtureId('author'),
    author: 'Архитектор',
    created_at: '2026-12-09T12:00:00Z',
    requirement_ids: [fixtureId('requirement')],
    source_versions: [{ version_id: versionId, sha256: fixtureHash('v1') }],
    revision: 1,
    resolution: 'pending',
    assumption: null,
    risk_id: null,
    resolution_reason: null,
    resolved_at: null,
    resolved_author: null,
    resolved_by: null,
    previous_revisions: [],
  },
  question: {
    id: fixtureId('question'),
    gap_key: 'retention',
    revision: 1,
    status: 'answered',
    mandatory_conflict_resolved: false,
    text: 'Как долго хранить?',
    basis: 'Нет срока',
    dependent_decision: 'Хранилище',
    blocking: true,
    requirement_ids: [fixtureId('requirement')],
    mandatory_conflict: null,
    previous_basis: null,
    previous_sources: [],
    requirement_basis_fingerprints: {},
    requirement_fingerprints: {},
    source_fingerprints: {},
    sources: [
      {
        file_id: fixtureId('file'),
        version_id: versionId,
        sha256: fixtureHash('v1'),
        fragment_id: fixtureId('fragment'),
        locator: { kind: 'lines', start: 3, end: 3, section: '', path: '' },
        quote: 'Данные хранятся.',
        status: 'verified',
        reason: null,
      },
    ],
  },
};
const receipt: BrdAddendum = {
  id: fixtureId('addendum'),
  operation_id: fixtureId('save'),
  source_version_id: versionId,
  source_sha256: fixtureHash('v1'),
  task_id: fixtureId('task'),
  author_id: fixtureId('author'),
  author: 'Архитектор',
  created_at: '2026-12-09T13:00:00Z',
  text: 'Ручная редакция: хранить 60 дней.',
  sha256: fixtureHash('supplement'),
  size: 20,
  storage_key: `${fixtureId('task')}/${fixtureId('addendum')}`,
  basis: [basis],
};
let records: BrdAddendum[] = [];
const commands: SaveBrdAddendum[] = [];
const server = setupServer(
  http.get('/api/document-versions/:id/addendum-sources', () => HttpResponse.json([basis])),
  http.get('/api/document-versions/:id/addendums', () => HttpResponse.json(records)),
  http.post('/api/document-versions/:id/addendum-prepare', () =>
    HttpResponse.json({
      source: {
        file_id: fixtureId('file'),
        version_id: versionId,
        task_id: fixtureId('task'),
        sha256: fixtureHash('v1'),
        mime_type: 'text/plain',
        size: 20,
        original_name: 'BRD.txt',
        uploaded_at: '2026-12-09T12:00:00Z',
        storage_key: `${fixtureId('task')}/${versionId}`,
      },
      basis: [basis],
      text: 'Предложенный текст.',
    }),
  ),
  http.post('/api/document-versions/:id/addendums', async ({ request }) => {
    commands.push(savedAddendumCommandSchema.parse(await request.json()));
    records = [receipt];
    return HttpResponse.json(receipt, { status: 201 });
  }),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  localStorage.clear();
  records = [];
  commands.length = 0;
});
function show() {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
        })
      }
    >
      <MemoryRouter>
        <BrdAddendums versionId={versionId} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
async function prepare() {
  const user = userEvent.setup();
  await user.click(await screen.findByRole('checkbox'));
  await user.click(screen.getByRole('button', { name: 'Подготовить дополнение' }));
  await screen.findByRole('textbox', { name: 'Текст уточнения' });
  return user;
}
it('cancels prepared text without accepting a document', async () => {
  show();
  const user = await prepare();
  await user.type(screen.getByRole('textbox'), ' Изменение.');
  await user.click(screen.getByRole('button', { name: 'Отмена' }));
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  expect(commands).toEqual([]);
  expect(records).toEqual([]);
});
it('replays the same authored command after a lost response and shows durable evidence', async () => {
  server.use(
    http.post('/api/document-versions/:id/addendums', async ({ request }) => {
      commands.push(savedAddendumCommandSchema.parse(await request.json()));
      records = [receipt];
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json(receipt, { status: 201 });
    }),
  );
  const rendered = show();
  const user = await prepare();
  await user.clear(screen.getByRole('textbox'));
  await user.type(screen.getByRole('textbox'), receipt.text);
  await user.click(screen.getByRole('button', { name: 'Сохранить дополнение' }));
  await screen.findByRole('alert');
  expect(screen.getByRole('textbox')).toBeDisabled();
  rendered.unmount();
  show();
  await user.click(await screen.findByRole('button', { name: 'Повторить сохранение' }));
  await screen.findByText(receipt.text, { selector: '.addendum-text p' });
  expect(commands).toHaveLength(2);
  expect(commands[0]).toEqual(commands[1]);
  expect(commands[0]?.text).toBe(receipt.text);
  expect(commands[0]?.decisions).toEqual([
    { decision_id: basis.decision.decision_id, revision: 1 },
  ]);
  expect(screen.getAllByText(receipt.text, { selector: '.addendum-text p' })).toHaveLength(1);
  await user.click(screen.getByText('Редакции, решения и источники', { exact: true }));
  expect(screen.getByRole('link', { name: 'Ответ · Как долго хранить?' })).toHaveAttribute(
    'href',
    `/questions?run=${basis.decision.run_id}&question=${basis.decision.question_id}&questions=all#decision-${basis.decision.decision_id}`,
  );
  expect(screen.getByRole('link', { name: 'Строка 3' })).toHaveAttribute(
    'href',
    expect.stringContaining(`version=${versionId}&fragment=${fixtureId('fragment')}`),
  );
});

it("does not replace another tab's unresolved save with the visible new draft", async () => {
  show();
  const user = await prepare();
  const key = addendumCommandKey(defaultTaskId, versionId);
  const other: SaveBrdAddendum = {
    operation_id: fixtureId('other-tab-save'),
    text: 'Already confirmed in another tab',
    decisions: [{ decision_id: basis.decision.decision_id, revision: 1 }],
  };
  localStorage.setItem(key, JSON.stringify(other));
  await user.clear(screen.getByRole('textbox'));
  await user.type(screen.getByRole('textbox'), 'My separately reviewed new draft');
  await user.click(screen.getByRole('button', { name: 'Сохранить дополнение' }));
  await screen.findByText(/В другой вкладке ещё уточняется результат сохранения/);
  expect(commands).toHaveLength(0);
  expect(readAddendumCommand(key)).toEqual(other);
  expect(screen.getByRole('textbox')).toHaveValue('My separately reviewed new draft');
});

it('preserves another operation when an earlier acknowledgement arrives', async () => {
  const key = addendumCommandKey(defaultTaskId, versionId);
  const command = {
    operation_id: fixtureId('newer-operation'),
    text: 'Newer confirmed text',
    decisions: [],
  };
  localStorage.setItem(key, JSON.stringify(command));
  await clearAddendumCommand(key, fixtureId('older-operation'));
  expect(readAddendumCommand(key)).toEqual(command);
  await clearAddendumCommand(key, command.operation_id);
  expect(readAddendumCommand(key)).toBeNull();
});

it('recovers an operation even when the shared pointer was lost', () => {
  const key = addendumCommandKey(defaultTaskId, versionId);
  const command = {
    operation_id: fixtureId('durable-operation'),
    text: 'Independently confirmed text',
    decisions: [],
  };
  localStorage.setItem(key + ':operation:' + command.operation_id, JSON.stringify(command));
  expect(readAddendumCommand(key)).toEqual(command);
});
