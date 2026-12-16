import { z } from 'zod';
import {
  mitigationBasisSchema,
  type MitigationCommand,
  type MitigationEvent,
  type MitigationReview,
} from '../../../shared/api/resources/mitigation-reviews';

export const selectionSchema = z.object({
  basis: mitigationBasisSchema,
  version: z.int(),
  proposalId: z.uuid().nullable(),
  content: z.object({ mitigation: z.string(), rationale: z.string(), scope: z.string() }),
  reason: z.string(),
  receipt: z.uuid().nullable(),
});
export type Selection = z.infer<typeof selectionSchema>;

export function selectBasis(basis: Selection['basis'], event?: MitigationEvent): Selection {
  const proposal =
    event && (event.action === 'propose' || event.action === 'refine') ? event.proposal : null;
  return {
    basis,
    version: event?.version ?? 0,
    proposalId: proposal?.proposal_id ?? null,
    content: proposal?.content ?? { mitigation: basis.risk.mitigation, rationale: '', scope: '' },
    reason: '',
    receipt: null,
  };
}

export function selectReceipt(event: MitigationEvent): Selection {
  const before = event.proposal.before;
  const basis = { decision: before.decision, risk: event.result ?? before.risk };
  return { ...selectBasis(basis, event), receipt: event.operation_id };
}

export function currentSelection(review: MitigationReview) {
  return {
    ...selectBasis(review.current, review.stale ? undefined : review.events.at(-1)),
    version: review.events.at(-1)?.version ?? 0,
  };
}

export function matches(selection: Selection, review: MitigationReview) {
  const active = currentSelection(review);
  return (
    selection.version === active.version &&
    selection.basis.decision.decision_id === review.current.decision.decision_id &&
    selection.basis.decision.revision === review.current.decision.revision &&
    selection.basis.risk.revision === review.current.risk.revision &&
    selection.basis.risk.id === review.current.risk.id &&
    selection.proposalId === active.proposalId
  );
}

export function editCommand(
  selection: Selection,
  action: 'edit' | 'confirm' | 'reject',
): MitigationCommand {
  const target = {
    operation_id: crypto.randomUUID(),
    expected_version: selection.version,
    expected_decision_revision: selection.basis.decision.revision,
    decision_id: selection.basis.decision.decision_id,
    expected_risk_revision: selection.basis.risk.revision,
  };
  if (!selection.proposalId) return { ...target, action: 'propose', content: selection.content };
  const proposal = { ...target, proposal_id: selection.proposalId };
  if (action === 'reject') return { ...proposal, action, reason: selection.reason };
  if (action === 'confirm') return { ...proposal, action };
  return { ...proposal, action: 'refine', content: selection.content };
}
