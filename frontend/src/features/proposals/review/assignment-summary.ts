import { zDecision } from '../../../shared/api/generated/zod.gen';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { catalogContext } from '../evidence/catalog-context';

function componentName(proposal: ProposalView, subject: { id: string; revision: number }) {
  const names = new Set<string>();
  for (const evidence of proposal.evidence) {
    if (evidence.entity_id !== subject.id || evidence.revision !== subject.revision) continue;
    const catalog = catalogContext(evidence);
    if (catalog?.kind === 'component' && catalog.name.trim()) names.add(catalog.name);
  }
  return names.size === 1 ? [...names][0] : undefined;
}

function assignmentSource(
  path: string,
  parsed: unknown,
  requirement: { id: string; revision: number },
) {
  const decision = zDecision.safeParse(parsed).data;
  if (
    !decision ||
    path !== `decisions/${decision.id}.json` ||
    decision.provenance.author !== 'architecture-design' ||
    decision.subject_refs.length !== 1 ||
    decision.requirement_refs.length !== 1
  )
    return null;

  const subject = decision.subject_refs[0]!;
  const ref = decision.requirement_refs[0]!;
  if (
    subject.kind !== 'object' ||
    ref.id !== requirement.id ||
    ref.revision !== requirement.revision
  )
    return null;
  return { subject, ref, text: decision.proposal };
}

// Shorten only the exact generated assignment. The diff keeps the full decision.
export function assignmentSummary(
  proposal: ProposalView,
  row: ProposalView['diff'][number],
  parsed: unknown,
) {
  const requirement = proposal.requirement;
  if (
    proposal.design_scope !== 'component_responsibility' ||
    row.before !== null ||
    !('code' in requirement) ||
    !requirement.code ||
    !proposal.rationale
  )
    return null;

  const source = assignmentSource(row.path, parsed, requirement);
  if (!source) return null;
  const { subject, ref } = source;
  const expected = `Component [${subject.id}] is responsible for requirement [${ref.id}] revision ${ref.revision}: ${requirement.text}\n${proposal.rationale}`;
  if (source.text !== expected) return null;

  const name = componentName(proposal, subject);
  return name
    ? `исполнителя для ${requirement.code} (редакция №${ref.revision}) — «${name}»`
    : null;
}
