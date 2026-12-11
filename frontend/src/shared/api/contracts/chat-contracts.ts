import type { z } from 'zod';
import { zChatSnapshot, zMessageView, zRunView } from '../generated/zod.gen';
export {
  zChatView as chatSchema,
  zRunSnapshotEvent as envelopeSchema,
  zMessageView as messageSchema,
  zRunView as runSchema,
  zChatSnapshot as snapshotSchema,
} from '../generated/zod.gen';
export type Run = z.infer<typeof zRunView>;
export type Snapshot = z.infer<typeof zChatSnapshot>;
export type Message = z.infer<typeof zMessageView>;
const terminalStatuses: ReadonlySet<Run['status']> = new Set(['completed', 'failed', 'cancelled']);
export const terminal = (run: Run) => terminalStatuses.has(run.status);
