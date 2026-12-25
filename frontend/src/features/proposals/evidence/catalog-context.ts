import type { ProposalView } from '../../../shared/api/resources/proposals';

export function catalogContext(
  evidence: ProposalView['evidence'][number],
): { name: string; kind: string } | null {
  if (!['object', 'component', 'asset'].includes(evidence.kind) || !evidence.context_text)
    return null;
  const lines = evidence.context_text.split('\n');
  const responsibility = lines[2]?.startsWith('deployment: ') ? lines[3] : lines[2];
  if (
    !lines[0]?.startsWith('name: ') ||
    !lines[1]?.startsWith('kind: ') ||
    responsibility !== `responsibility: ${evidence.quote}`
  )
    return null;
  return { name: lines[0].slice(6), kind: lines[1].slice(6) };
}
