import { useEffect, useMemo, useSyncExternalStore } from 'react';
import type { Document } from '../../shared/api/resources/documents';
import { sessionStore } from '../../shared/storage/session-storage';
import { useSavedWork } from './saved-work';

export type DocumentSelection = ReturnType<typeof useDocumentSelection>;

export function useDocumentSelection(documents: Document[] | undefined) {
  const { analysisDraft } = useSavedWork();
  const raw = useSyncExternalStore(sessionStore.subscribe, analysisDraft.snapshot);
  const draft = useMemo(
    () => (raw ? analysisDraft.read() : { versionIds: [], scope: '' }),
    [raw, analysisDraft],
  );
  const archived = useMemo(
    () => new Set(documents?.flatMap((document) => document.archived_version_ids)),
    [documents],
  );
  // A saved draft can outlive an archive operation. Only use it for new
  // searches after loading availability. A pending command owns its original IDs.
  const available = useMemo(
    () => draft.versionIds.filter((id) => !archived.has(id)),
    [draft, archived],
  );
  const selected: ReadonlySet<string> = new Set(documents ? available : []);
  useEffect(() => {
    if (available.length !== draft.versionIds.length)
      analysisDraft.save({ ...draft, versionIds: available });
  }, [analysisDraft, available, draft]);

  function toggle(id: string) {
    if (!documents || archived.has(id)) return;
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    analysisDraft.save({ ...draft, versionIds: [...next] });
  }
  function selectVersion(ids: string[], id: string) {
    if (!documents || archived.has(id)) return;
    const versions = new Set(ids);
    analysisDraft.save({
      ...draft,
      versionIds: [...available.filter((v) => !versions.has(v)), id],
    });
  }
  function setScope(scope: string) {
    analysisDraft.save({ scope, versionIds: available });
  }
  return { selected, toggle, selectVersion, scope: draft.scope, setScope };
}
