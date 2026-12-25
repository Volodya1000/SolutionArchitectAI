import type { z } from 'zod';
import {
  zChatView,
  zChatTitleEvent,
  zChatSnapshot,
  zMessageView,
  zRunView,
} from '../generated/zod.gen';
export {
  zRunSnapshotEvent as envelopeSchema,
  zMessageView as messageSchema,
  zRunView as runSchema,
} from '../generated/zod.gen';
// Titles and snapshots saved before discussion badges have no subject field.
export const chatSchema = zChatView.extend({
  discussion_kind: zChatView.shape.discussion_kind.default(null),
});
export const chatListSchema = chatSchema.array();
export const chatTitleSchema = zChatTitleEvent.extend({ payload: chatSchema });
export const snapshotSchema = zChatSnapshot.extend({ chat: chatSchema });
export type Run = z.infer<typeof zRunView>;
export type Snapshot = z.infer<typeof zChatSnapshot>;
export type Message = z.infer<typeof zMessageView>;
const terminalStatuses: ReadonlySet<Run['status']> = new Set(['completed', 'failed', 'cancelled']);
export const terminal = (run: Run) => terminalStatuses.has(run.status);
