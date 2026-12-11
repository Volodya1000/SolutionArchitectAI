import { savedAddendumCommandSchema } from '../../../shared/api/resources/brd-addendums';

export const addendumCommandKey = (taskId: string, versionId: string) =>
  `brd-addendum:${taskId}:${versionId}`;
export function readAddendumCommand(key: string) {
  try {
    const value = localStorage.getItem(key);
    const parsed = savedAddendumCommandSchema.safeParse(
      value ? (JSON.parse(value) as unknown) : null,
    );
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}
