export function sourceAddress(versionId: string, fragmentId: string | null, runId: string | null) {
  const query = new URLSearchParams({ version: versionId });
  if (fragmentId) query.set('fragment', fragmentId);
  if (runId) query.set('run', runId);
  return `/documents?${query.toString()}`;
}

export function sameSourceAddress(left: string, right: string): boolean {
  const leftUrl = new URL(left, 'https://workspace.invalid');
  const rightUrl = new URL(right, 'https://workspace.invalid');
  leftUrl.searchParams.sort();
  rightUrl.searchParams.sort();
  return leftUrl.href === rightUrl.href;
}
