# Applicability confirmation implementation plan

> Execute inline with superpowers:executing-plans and test-driven-development.

**Goal:** Let the architect resolve ambiguous applicability without trusting model
assertions or permitting unsupported/stale proposals to be accepted or published.

**Architecture:** Existing proposal workflow, one trusted server record and a
versioned documentary CheckResult audit. Preserve DesignResponse and publication
wire protocol. New HTTP review DTOs belong to Application inbound models.

**Spec:** [Design](../specs/2026-12-03-applicability-confirmation-design.md).

## Tasks

- [x] Integrate current main into feature ancestry; preserve both conflict sides
  and main transport. Record refs and parent retarget coordination.
- [x] RED→GREEN pure snapshot/coverage/readiness tests, including mixed catalogue,
  known-rule override rejection, semantic acknowledgment and archived DR-06.
  Add focused `applicability_models`, snapshot/review helpers and guard integration.
- [x] Add nullable proposal review persistence/migration and command replay.
  Implement task-authorized GET/POST review operations with locked snapshot CAS;
  test real HTTP/PostgreSQL/Git auth/stale/TOCTOU and source denial.
- [x] Revalidate trusted review in acceptance; bind its audit CheckResult and
  enforce accepted certificates in publication before reservation/freeze.
- [x] Add review UI/API types and focused UI tests; regenerate public API output.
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


Main was merged as `6b7c3fe8746ee73e018c8f43895e0c0ad79a03b8`, preserving
`1d4324ba985ef5635cf33f0d1018357bbc6b6c80` (#35) and
`8777070917d724d6ca9ed956021bab98d10b1592` (#33). The remote PR still targets
`codex/architecture-design-6a`; retargeting to main requires parent coordination.
The first real browser pass confirmed then reached ready; its form collapsed on
the status refresh, so the final workflow explicitly reopens the durable review
before recording its actor and choices. The final pass accepted and separately
published. No production citation repair or real model inference was used.
