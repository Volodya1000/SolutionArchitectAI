import { QueryClient } from '@tanstack/react-query';
import { afterEach, expect, it, vi } from 'vitest';
import { chatSchema, runSchema, scopeKey, type Snapshot } from '../../shared/api/client';
import { subscribeToRun } from './run-events';

const sources: ControlledSource[] = [];
class ControlledSource {
  onmessage: ((event: MessageEvent<string>) => void) | null = null;
  onerror: (() => void) | null = null;
  close = vi.fn();
  constructor() {
    sources.push(this);
  }
  receive(value: unknown) {
    this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(value) }));
  }
}
const chat = chatSchema.parse({
  id: '00000000-0000-4000-8000-000000000001',
  task_id: '00000000-0000-4000-8000-000000000002',
  title: 'Новый чат',
  title_state: 'pending',
  created_at: '2026-12-07T00:00:00Z',
});
const run = runSchema.parse({
  id: '00000000-0000-4000-8000-000000000003',
  chat_id: chat.id,
  assistant_message_id: '00000000-0000-4000-8000-000000000004',
  status: 'completed',
  sequence: 3,
  content: 'Separate payment responsibilities',
  incomplete: false,
  error_code: null,
  model: 'fake-chat',
  config_digest: 'synthetic',
  created_at: '2026-12-07T00:00:00Z',
});
const key = [...scopeKey, 'chat', chat.id];

function subscribe() {
  vi.stubGlobal('EventSource', ControlledSource);
  const client = new QueryClient();
  client.setQueryData<Snapshot>(key, {
    chat,
    messages: [],
    runs: [{ ...run, status: 'running', sequence: 1 }],
  });
  client.setQueryData([...scopeKey, 'chats'], [chat]);
  const stop = subscribeToRun(client, chat.id, run.id, vi.fn());
  return { client, stop, source: sources[0]! };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  sources.length = 0;
});

it('keeps the completed answer subscription for a late title and updates the common list and snapshot', () => {
  const { client, source, stop } = subscribe();
  source.receive({ run_id: run.id, sequence: run.sequence, payload: run });
  expect(source.close).not.toHaveBeenCalled();
  const titled = {
    ...chat,
    title: 'Payment service boundaries',
    title_state: 'completed',
    title_revision: 2,
  };
  source.receive({ kind: 'chat_title', run_id: run.id, payload: titled, final: true });
  expect(client.getQueryData([...scopeKey, 'chats'])).toEqual([titled]);
  expect(client.getQueryData<Snapshot>(key)?.chat).toEqual(titled);
  expect(source.close).toHaveBeenCalledOnce();
  stop();
  client.clear();
});

it('does not replace a manual name with a delayed event from an older revision', () => {
  const { client, source, stop } = subscribe();
  const manual = {
    ...chat,
    title: 'Новый чат',
    title_state: 'manual',
    title_revision: 5,
    pinned: true,
    pinned: true,
  };
  client.setQueryData([...scopeKey, 'chats'], [manual]);
  source.receive({
    kind: 'chat_title',
    run_id: run.id,
    payload: { ...chat, title: 'Old generated title', title_state: 'completed', title_revision: 2 },
    final: true,
  });
  expect(client.getQueryData([...scopeKey, 'chats'])).toEqual([manual]);
  expect(client.getQueryData<Snapshot>(key)?.chat).toEqual(manual);
  stop();
  client.clear();
});

it('ends the title wait after 45 seconds and does not reconnect after the answer is complete', () => {
  vi.useFakeTimers();
  const { client, source, stop } = subscribe();
  source.receive({ run_id: run.id, sequence: run.sequence, payload: run });
  vi.advanceTimersByTime(45000);
  expect(source.close).toHaveBeenCalledOnce();
  source.onerror?.();
  vi.advanceTimersByTime(5000);
  expect(sources).toHaveLength(1);
  stop();
  client.clear();
});
