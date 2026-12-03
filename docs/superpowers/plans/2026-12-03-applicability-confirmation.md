# Applicability confirmation implementation plan

> Execute inline with superpowers:executing-plans and test-driven-development.

**Goal:** Let the architect resolve ambiguous applicability without trusting model
assertions or permitting unsupported/stale proposals to be accepted or published.

**Architecture:** Existing proposal workflow, one trusted server record and a
versioned documentary CheckResult audit. Preserve DesignResponse and publication
wire protocol. New HTTP review DTOs belong to Application inbound models.

**Spec:** [Design](../specs/2026-12-03-applicability-confirmation-design.md).

## Tasks

- [ ] Integrate current main into feature ancestry; preserve both conflict sides
  and main transport. Record refs and parent retarget coordination.
- [ ] RED→GREEN pure snapshot/coverage/readiness tests, including mixed catalogue,
  known-rule override rejection, semantic acknowledgment and archived DR-06.
  Add focused `applicability_models`, snapshot/review helpers and guard integration.
- [ ] Add nullable proposal review persistence/migration and command replay.
  Implement task-authorized GET/POST review operations with locked snapshot CAS;
  test real HTTP/PostgreSQL/Git auth/stale/TOCTOU and source denial.
- [ ] Revalidate trusted review in acceptance; bind its audit CheckResult and
  enforce accepted certificates in publication before reservation/freeze.
- [ ] Add review UI/API types and focused UI tests; regenerate public API output.
  Demonstrate real app confirm→ready→accept→publish using fake inference only.
- [ ] Run configured checks once per finalized change, exact-head CI and intended
  main integration checks. Publish only PR #34; give the parent exact retarget
  diff/base and all evidence for independent review.

## Review focus

- Imported or forged applicability CheckResult must not become trusted approval.
- Complete catalogue and current source permissions must be checked server-side.
- Same-operation replay must not apply different rows or skip stale verification.
- A known formal mandatory rule cannot be excluded through the human action.
- An edited accepted candidate cannot inherit an old scope confirmation at publish.

## Ledger

Owner explicitly requested implementation now; design/discovery approval is not
re-requested. Parent independent review supersedes another author-arranged final
review. The existing local architect `can_write` boundary remains the authority;
no new RBAC system is introduced. Accepted-decision revision remains out of scope.
