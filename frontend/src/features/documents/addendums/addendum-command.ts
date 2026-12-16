import {
  savedAddendumCommandSchema,
  type SaveBrdAddendum,
} from '../../../shared/api/resources/brd-addendums';

export const addendumCommandKey = (taskId: string, versionId: string) =>
  `brd-addendum:${taskId}:${versionId}`;
function parseCommand(value: string | null) {
  try {
    const parsed = savedAddendumCommandSchema.safeParse(
      value ? (JSON.parse(value) as unknown) : null,
    );
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

export function readAddendumCommand(key: string) {
  try {
    const primary = parseCommand(localStorage.getItem(key));
    if (primary) return primary;
    const prefix = key + ':operation:';
    for (const candidate of Object.keys(localStorage).sort()) {
      if (!candidate.startsWith(prefix)) continue;
      const command = parseCommand(localStorage.getItem(candidate));
      if (command) return command;
    }
    return null;
  } catch {
    return null;
  }
}

export async function claimAddendumCommand(key: string, command: SaveBrdAddendum) {
  const claim = () => {
    const existing = readAddendumCommand(key);
    const normalized = savedAddendumCommandSchema.parse(command);
    if (existing && JSON.stringify(existing) !== JSON.stringify(normalized)) return false;
    // Separate operation records survive cross-process localStorage visibility delays.
    localStorage.setItem(key + ':operation:' + command.operation_id, JSON.stringify(normalized));
    localStorage.setItem(key, JSON.stringify(normalized));
    return true;
  };
  if (navigator.locks) return navigator.locks.request(key, claim);
  return claim();
}

export async function clearAddendumCommand(key: string, operationId: string) {
  const clear = () => {
    localStorage.removeItem(key + ':operation:' + operationId);
    if (parseCommand(localStorage.getItem(key))?.operation_id === operationId) {
      localStorage.removeItem(key);
    }
  };
  if (navigator.locks) return navigator.locks.request(key, clear);
  clear();
}
