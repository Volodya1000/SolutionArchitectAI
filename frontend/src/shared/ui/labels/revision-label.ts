export function revisionLabel(label: string, sha: string): string {
  return label
    .split(' · ')
    .filter((part) => part !== sha && part !== sha.slice(0, 8))
    .join(' · ');
}
