import { expect, it } from 'vitest';
import { chatSchema } from './chat-contracts';
import { applyChatMetadata, mergeChatMetadata, reconcileChats } from './chat-metadata';

const initial = chatSchema.parse({
  id: '00000000-0000-4000-8000-000000000001',
  task_id: '00000000-0000-4000-8000-000000000002',
  title: 'Новый чат',
  created_at: '2026-12-07T00:00:00Z',
  title_state: 'pending',
});
const manual = {
  ...initial,
  title: 'Новый чат',
  title_state: 'manual' as const,
  title_revision: 3,
};
const generated = {
  ...initial,
  title: 'Payment service boundaries',
  title_state: 'completed' as const,
  title_revision: 2,
};

it('keeps a newer manual name against a delayed title event and delayed list response', () => {
  expect(mergeChatMetadata(manual, generated)).toEqual(manual);
  expect(reconcileChats([manual], [generated])).toEqual([manual]);
});

it('accepts a newer model title and preserves unrelated chat data', () => {
  expect(mergeChatMetadata(initial, generated)).toEqual(generated);
  const pinned = { ...generated, pinned: true };
  expect(mergeChatMetadata(manual, pinned)).toEqual({ ...manual, pinned: true });
  expect(reconcileChats(undefined, [generated])).toEqual([generated]);
});

it('updates only the matching conversation and tolerates an unloaded snapshot', () => {
  const snapshot = { chat: initial, messages: [], runs: [] };
  expect(applyChatMetadata(snapshot, generated)?.chat).toEqual(generated);
  expect(
    applyChatMetadata(snapshot, { ...generated, id: '00000000-0000-4000-8000-000000000003' }),
  ).toBe(snapshot);
  expect(applyChatMetadata(undefined, generated)).toBeUndefined();
});

it('merges topic state independently from a delayed or newer title', () => {
  const closed = { ...manual, state: 'closed' as const, state_revision: 1 };
  expect(mergeChatMetadata(closed, generated)).toEqual(closed);
  expect(mergeChatMetadata(closed, { ...generated, title_revision: 4 })).toEqual({
    ...generated,
    title_revision: 4,
    state: 'closed',
    state_revision: 1,
  });
  const resumed = { ...initial, state: 'open' as const, state_revision: 2 };
  expect(mergeChatMetadata(closed, resumed)).toEqual({ ...manual, state_revision: 2 });
});

it('recovers a valid chat list when older cached data cannot be read', () => {
  expect(reconcileChats({ chats: [manual] }, [generated])).toEqual([generated]);
});

it('rejects an invalid incoming title revision before it can replace a manual title', () => {
  expect(() => reconcileChats([manual], [{ ...generated, title_revision: 'wrong' }])).toThrow(
    /title_revision/,
  );
});
