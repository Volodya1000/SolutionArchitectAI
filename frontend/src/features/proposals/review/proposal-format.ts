import { type ProposalView } from '../../../shared/api/resources/proposals';
import {
  displaySegments,
  displayTitle,
  parseCodedRow,
} from '../../../shared/ui/content/display-text';
export function proposalTitle(request: string): string {
  const prefix = request.split(': ')[0]?.trim();
  if (prefix && prefix.length >= 12 && prefix.length <= 90) return prefix;
  const full = displayTitle(request, 'Предложение изменения', Infinity);
  if (full.length <= 90) return full;
  const clipped = full.slice(0, 90);
  const boundary = clipped.lastIndexOf(' ');
  return boundary > 0 ? `${clipped.slice(0, boundary)}…` : 'Предложение изменения';
}

export function rationaleText(proposal: ProposalView): string | null {
  if (!('text' in proposal.requirement)) return proposal.rationale;
  const original = proposal.requirement.text;
  const row = parseCodedRow(original);
  if (!row || !proposal.rationale) return proposal.rationale;
  return displaySegments(proposal.rationale)
    .map((segment) => (segment.code ? segment.text : segment.text.replaceAll(original, row.text)))
    .join('');
}
