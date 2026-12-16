import { z } from 'zod';
import {
  zAddendumBasis,
  zAddendumRefinementBasis,
  zBrdAddendumView,
  zPreparedBrdAddendum,
  zSaveBrdAddendum,
} from '../generated/zod.gen';
import { useTaskApiFactory, type TaskScope } from '../scope/task-context';

export const savedAddendumCommandSchema = zSaveBrdAddendum;
export type AddendumBasis = z.infer<typeof zAddendumBasis>;
export type RefinementBasis = z.infer<typeof zAddendumRefinementBasis>;
export type AddendumCandidate = AddendumBasis | RefinementBasis;
export type BrdAddendum = z.infer<typeof zBrdAddendumView>;
export type SaveBrdAddendum = z.infer<typeof zSaveBrdAddendum>;
export type RefinementPin = NonNullable<SaveBrdAddendum['refinements']>[number];
export type DecisionPin = SaveBrdAddendum['decisions'][number];

function createApi(scope: TaskScope) {
  const path = (versionId: string) => `/document-versions/${encodeURIComponent(versionId)}`;
  return {
    addendumSources: (versionId: string) =>
      scope.resource(
        `${path(versionId)}/addendum-sources`,
        z.array(z.union([zAddendumBasis, zAddendumRefinementBasis])),
      ),
    listAddendums: (versionId: string) =>
      scope.resource(`${path(versionId)}/addendums`, z.array(zBrdAddendumView)),
    prepareAddendum: (
      versionId: string,
      decisions: DecisionPin[],
      refinements: RefinementPin[] = [],
    ) =>
      scope.resource(`${path(versionId)}/addendum-prepare`, zPreparedBrdAddendum, {
        method: 'POST',
        body: JSON.stringify({ decisions, refinements }),
        headers: { 'Content-Type': 'application/json' },
      }),
    saveAddendum: (versionId: string, command: SaveBrdAddendum) =>
      scope.resource(`${path(versionId)}/addendums`, zBrdAddendumView, {
        method: 'POST',
        body: JSON.stringify(command),
        headers: { 'Content-Type': 'application/json' },
      }),
  };
}
export const useBrdAddendumApi = () => useTaskApiFactory(createApi);
