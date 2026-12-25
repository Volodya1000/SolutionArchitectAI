import type { ProposalView, StartFirstDesign } from '../../../shared/api/resources/proposals';

export type FirstDesignBasis = Extract<ProposalView['requirement'], { digest: string }>;

// Both corrections and fresh attempts must target the snapshot the architect saw.
export function firstDesignCommand(
  proposal: ProposalView,
  basis: FirstDesignBasis,
): StartFirstDesign {
  return {
    operation_id: crypto.randomUUID(),
    design_scope: 'initial_architecture',
    expected_version: proposal.base_version,
    expected_digest: proposal.base_digest,
    expected_base_head: proposal.base_head,
    expected_observed_head: proposal.observed_head,
    analysis_digest: basis.digest,
    confirm_evidence: true,
    selection: null,
    replace_existing: basis.previous?.replaces_draft ?? false,
  };
}
