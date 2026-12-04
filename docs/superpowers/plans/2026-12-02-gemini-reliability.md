# Gemini reliability investigation plan

**Goal:** diagnose and reduce unsafe ArchitectureDesignAgent outcomes on the fixed
`gemini-3.1-flash-lite`, retaining strict validation and human acceptance.

**Execution:** inline, without agents. The user's detailed investigation specification
authorizes experiments, scoped fixes, regression tests and updates to PR #34.
No merge, model substitution, corpus edits or published-history rewrite.

## Baseline and boundaries

- PR #34: `7e3d021235e46c6ea864acb75edad6d509238359`.
- Base: `37094473c11a7ccaf36c320fdd8fc22de9850224`; also merge-base with main.
- Main: `1d4324ba985ef5635cf33f0d1018357bbc6b6c80`, including #33 and #35.
- Work starts directly from PR HEAD; no base change is necessary for diagnosis.
- Frozen manifest: `46ae052b6fdaccadabebf73c0b7d29de4c0ed459a506e36c3039310ace45f598`.

## Tasks and evidence gates

- [x] Replay every archived attempt through decoder, domain validator and preview;
  retain per-observation causes, message/schema/pack hashes and independent checks.
- [x] Freeze an experiment matrix and control perturbations before real runs.
  A changes diagnostics only; B adds the last actual response to A. C changes only
  the LLM projection. S1 changes only the external schema. Native probes are bounded.
- [x] Run sequential DR-02 correction probes first, then DR-07/09 prompt/context
  probes. Same model, temperature, output cap, request/deadline/correction budgets.
  Persist each attempt before continuing; stop a block on 429 and retain Retry-After.
- [x] Implement only evidenced changes, with failing then passing targeted tests:
  reference diagnostics, bounded correction protocol, projection if beneficial,
  accepted-decision identity/scope handling, creation review guard, transient ref lock.
- [x] Verify revision/source completeness, trust boundaries and common budget.
  Evaluate citation identity, exactness, semantic support and completeness separately.
- [x] Freeze the selected minimal variant; run DR-01–09 ×3 only after short probes
  show substantive improvement. Run precommitted perturbations separately, without tuning.
- [x] Run backend static and relevant unit/adapter/integration checks, update
  CHANGELOG and a single detailed evidence report, commit/push to existing PR branch,
  inspect mandatory CI. Do not infer merge readiness from CI alone.

## Review focus

- Unknown natural-language responsibility is not a formal suitability proof.
- Decision scope cannot be inferred solely from requirement ID or generated UUID.
- Archived source revisions and exact quotes must survive projection unchanged.
- Model output remains untrusted, including during correction; retain one bounded answer.
- Git writer contention must preserve a retryable ready proposal when HEAD is unchanged.

## Architectural choices to test

The preferred approach is precise feedback plus a lossless reduction of duplicated
LLM data, keeping the original server snapshot and internal contract. A compact
external DTO is a separate diagnostic variant, not a second business validator.
Prompt expansion and native full-schema retries have no default priority. Where
typed Domain facts cannot establish safety, require an explicit expert decision.

## Progress ledger

- Offline: all 27 original input/pack SHA and manifests reproduced; every archived
  response replayed. `replay-before.json` records each attempt. Baseline targeted
  tests: 67 passed (outside sandbox; sandbox asyncio Runner shutdown hangs).
- A1 probes 1/2/3: HTTP 503, no model content. First lacked explicit
  `http_socket_options=()`; 2/3 match #35 transport. B1 probe 1 also 503.
- B1 probe 2: corrected only owner S1 to the actual SYSTEM alias, retaining every
  other field and strict string types. Seed request/correction count against the
  same logical 3-request budget; only one new paid call was needed.
- C1: lossless SourcePin table reduces pack chars 30,774→15,628 (DR-02),
  36,113→18,471 (DR-07), 40,488→19,835 (DR-09). Expansion equals full original JSON.
  DR-02 generated valid component/owner; DR-07 still invented unnecessary creation.
- P1 DR-07: 3 attempts, reuse intent but Source aliases in object references,
  missing selected requirement evidence, and alternative duplicates the choice.
- Ruling: do not adopt C1/P1 from these probes. Production schema/prompt/context
  remain baseline. G1 safety guards are independently replayable offline.
- Decision fixes: references determine accepted assignment scope, not UUID or prose.
  Unknown scope needs review; typed non-component subjects can be independent.
  Agent returns a concrete cited preflight question for existing assignments.
- Creation guard: reject certainty from text matching. Existing components must
  all be formally excluded or require expert input. This deliberately also limits
  automatic creation in DR-02/08 because frozen corpus has no typed role proof.
- Git lock: real regression failed with git_head_conflict before fix, then all
  13 real Git ref guard tests passed with git_ref_busy and retryable ready proposal.
- User prohibits multi-agent systems; all implementation/review is inline.

- F1 frozen at c962135: all source hashes still match after 27 original runs and
  3 held-out controls. 35 final + 3 held-out SDK attempts; no tuning on controls.
- Final outcomes: 9 ready, 16 needs_input, 1 timeout, 1 unavailable. All three
  DR-02 repair owner/type; all three DR-07 raw create blocked; DR-09 cites accepted
  Decision revision 6 without model calls. DR-06 completeness remains a blocker.
- Supplemental native admission ablations after F1: array bounds alone reproduce
  HTTP 400; string bounds and oneOf alone admit HTTP 200. Not adopted in production.
- Final local verification: 106 targeted, 932 unit (1 platform skip), 13 real Git,
  15 PostgreSQL/Git acceptance tests; backend-static passed. First source CI has
  all executable gates green; a report directory link failure is corrected in
  the final evidence package. Mandatory CI is checked again on the final HEAD.
- Full report retains all negatives and explicitly withholds merge recommendation.
  No merge, base change, history rewrite, model replacement or human approval.
