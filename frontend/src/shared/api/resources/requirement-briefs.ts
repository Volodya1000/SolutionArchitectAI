import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';
import { zBriefMismatch, zProposedBrief, zRequirementBrief } from '../generated/zod.gen';
import { useTaskScope, type TaskScope } from '../scope/task-context';

export type RequirementBrief = z.infer<typeof zRequirementBrief>;
export type BriefMismatch = z.infer<typeof zBriefMismatch>;

function briefList(scope: TaskScope, runId: string) {
  return {
    path: '/extractions/' + encodeURIComponent(runId) + '/briefs',
    key: [...scope.key, 'requirement-briefs', runId],
  };
}

export function briefText(brief?: RequirementBrief) {
  return brief?.revision ? brief.selected_text : brief?.suggestion;
}

export function useBriefs(runId: string, enabled: boolean) {
  const scope = useTaskScope();
  const { key, path } = briefList(scope, runId);
  return useQuery({
    queryKey: key,
    enabled,
    retry: false,
    queryFn: () => scope.resource(path, z.array(zRequirementBrief)),
    select: asMap,
  });
}

function asMap(rows: RequirementBrief[]) {
  return new Map(rows.map((item) => [item.requirement_id, item]));
}

export function useBriefReview(runId: string, brief: RequirementBrief) {
  const scope = useTaskScope();
  const client = useQueryClient();
  const list = briefList(scope, runId);
  const url = list.path + '/' + encodeURIComponent(brief.requirement_id);
  const basis = { fingerprint: brief.fingerprint, revision: brief.revision };
  const suggest = useMutation({
    mutationFn: () =>
      scope.resource(url + '/suggest', z.union([zProposedBrief, zBriefMismatch]), {
        method: 'POST',
        body: JSON.stringify(basis),
      }),
    retry: false,
    onError: () => client.invalidateQueries({ queryKey: list.key }),
  });
  const choose = useMutation({
    mutationFn: (text: string | null) =>
      scope.resource(url, z.union([zRequirementBrief, zBriefMismatch]), {
        method: 'PUT',
        body: JSON.stringify({ ...basis, text }),
      }),
    retry: false,
    onSuccess: async (result) => {
      if ('reason' in result) return;
      await client.cancelQueries({ queryKey: list.key });
      client.setQueryData<RequirementBrief[]>(list.key, (rows) =>
        rows?.map((row) => (row.requirement_id === result.requirement_id ? result : row)),
      );
    },
    onError: () => client.invalidateQueries({ queryKey: list.key }),
  });
  return { suggest, choose };
}
