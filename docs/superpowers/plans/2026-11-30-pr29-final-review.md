# PR 29 final architecture review implementation plan

Historical plan: the subsequent decision removes the custom symbol-origin AST
checker and its exclusive tests. Current policy is direct Grimp allowlists plus
Mypy `implicit_reexport = false` and review rules; see the canonical
[architecture](../../technical/backend-architecture.md). Public cleanup and
checkpoint compatibility work below remain in place.

> **For agentic workers:** Use superpowers:executing-plans for integration; independent public API and checkpoint tasks use isolated worktrees under superpowers:dispatching-parallel-agents.

**Goal:** Resolve the final review of PR #29 without revisiting accepted architecture.

**Architecture:** Keep Grimp for direct module edges. Add configurable allowlists and a bounded static AST name-origin resolver. Move components according to actual consumers, preserving HTTP and durable workflow behavior.

**Tech Stack:** Python 3.13, import-linter/Grimp, AST, FastAPI, LangGraph AsyncPostgresSaver, PostgreSQL.

**Spec:** User task in this thread, sections 2–10; reviewed HEAD `5ce98e533a6b932f3f0fe99c804a0cbc8727f7ef`.

## Global constraints

- Continue `codex/backend-architecture-refactor`, PR #29; never merge.
- Keep direct dependencies distinct from allowed service implementation dependencies.
- Preserve HTTP URLs, operation IDs, schemas, errors, SSE and authorization; compare OpenAPI to `c764ecf44bcffdb587b85058ab0587c2c09ab941`.
- Generate historical checkpoint only in a separate old checkout with real PostgreSQL; no paid LLM calls.
- Do not weaken existing checks or coverage; use repository quality commands.

## Review focus

- Dot-separated package boundaries, new private modules, independent second policy.
- Aliases, relative imports, module attributes, TYPE_CHECKING, init and chained reexports.
- Local public definitions must not inherit the origin of constructor annotations.
- Server authorization context cannot become a client-writable HTTP field.
- Interrupted, completed and mismatched-cycle checkpoints must preserve durable results and accounting.

## Task 1: Generic direct-import contract

**Files:** `tools/allowed_imports_contract.py`, `backend/.importlinter`, `backend/tests/quality/test_application_public_boundary.py`.

- [ ] Add real CLI fixture tests for multiple sources/targets/allowed trees, independent configuration, exact package boundaries and invalid configuration; run RED against old registration.
- [ ] Replace hardcoded contract with `AllowedImportsContract`, declaring required configuration fields and validating names, containment and graph existence. Reuse the existing direct-edge algorithm.
- [ ] Run boundary tests and commit the independently usable contract.

## Task 2: Static symbol origins

**Files:** `tools/import_origins.py`, generic contract, boundary tests.

- [ ] Add negative real CLI fixtures for direct/alias/init/chained symbol reexports, module aliases and attributes, relative/TYPE_CHECKING/star imports; positive public classes, DTO reexports and internal service dependencies. Observe failure against module-only checks.
- [ ] Resolve static import bindings and attribute chains from source AST without importing product modules. Track name cycles, ordinary scopes and relative module names. Reject unresolved wildcard boundary imports.
- [ ] Run the full boundary suite; temporarily disable origin analysis, confirm negative cases fail, restore source and rerun. Commit.

## Task 3: Public contracts and HTTP audit

**Files:** Application public packages, affected DI/persistence/Presentation imports and relevant tests.

- [ ] Trace actual consumers and move failure mapping, publication orchestration, actor context and exclusive HTTP views to appropriate existing internal/Presentation packages.
- [ ] Audit remaining public operation signatures/helpers; record justified retained domain/DTO types.
- [ ] Preserve semantics using focused unit/integration tests and compare exported OpenAPI byte-for-byte to old checkout; commit.

## Task 4: Real checkpoint upgrade

**Files:** Specialized compatibility driver, phase fixtures and focused regression tests if an incompatibility is demonstrated.

- [ ] Separate old/new subprocesses and checkouts share real PostgreSQL. Run A partial extraction, B interrupt/resume, C unresolved mandatory conflict, D completed idempotency and E next/mismatched cycle.
- [ ] Assert durable operation/thread/result/evidence/answer/budget/resume invariants and deterministic LLM call counts through fresh sessions.
- [ ] Fix only demonstrated defects, rerun and commit tooling plus reproducible evidence with exact SHAs.

## Task 5: Documentation and acceptance

**Files:** `AGENTS.md`, `docs/technical/backend-architecture.md`, `CHANGELOG.md`, dedicated acceptance evidence.

- [ ] Document configurable allowlist, static scope, public responsibility criteria, ParsedDocument policy and checkpoint commands/results/limits.
- [ ] Integrate isolated commits, run backend static/unit/integration, quality probes, repository/frontend/contracts/security and required full CI without bypassing hooks.
- [ ] Review the combined branch, push existing PR branch, inspect latest mandatory CI; report evidence and remaining blockers without claiming unperformed checks.

## Execution ledger

- Initial checkout was clean on unrelated `work`; fetched PR head and created requested local branch at reviewed SHA.
- User explicitly requested autonomous execution; intermediate design/plan approvals are omitted as instructed.
- Public API and checkpoint tasks run in separate sibling worktrees; root owns import contract and final integration.

- Task 1 complete: `1f34015`; original 12 and generic 16 CLI cases pass; strict Mypy/Ruff pass. Pylint field inference subsequently fixed by typed tuple normalization (no suppression).
- Task 2 complete: 59 real CLI cases pass, 15/15 negative origin cases killed by disabling origin analysis; source restored and passing. Pylint 10/10, Mypy strict and WPS231 pass. External squashed Grimp nodes remain opaque rather than parsing third-party packages as local export trees.
- Fixture correction: existing positive transitive-dependency setup previously overwrote the injected service import; setup now preserves it.
- Environment finding: default sandbox cannot wake/close asyncio.to_thread loops reliably; the minimal unchanged Python reproducer succeeds under escalation. Integration and async suites use escalation, with no product workaround.

- Independent whole-branch review found three Important ordinary Python scope gaps. Added real CLI regressions (3 RED), then merged `if` alternatives, resolved function globals after module binding collection and excluded class namespaces from method globals. Final boundary plus layer gate: 64 passed. Sequential alias rebinding remains a positive regression.
- Strict configuration exposed incomplete synthetic packages in the existing unrelated import-contract probes; updated fixture package trees, preserving checks and assertions.
- Public audit integrated as 0d89d9c, 679bbbb, abf1fbe. All exclusively HTTP models moved without OpenAPI change; base c764ecf and current exports both 417346 bytes, SHA-256 e4cc12664b2ea5c1de7362d0c2a74c5dd64ce4cce3041fbf3d88570ffb9147cb.
- Checkpoint tooling integrated as 7232b50, cb4154e, ada97f4. Independent review mutation-confirmed three proof gaps (A final requirements, C mandatory review, exact resume versions); author is strengthening assertions before final integrated experiment. No product compatibility defect demonstrated.

- Tasks 3–4 complete: focused public audit, byte-identical baseline OpenAPI and genuine PostgreSQL A–E upgrade on clean integrated f4163759b24c990a578758e03e71b4e483c58a18. Independent verifier review fixed with 21/21 rejected evidence mutations. No product compatibility layer necessary.
- Task 5 local acceptance complete: backend static (strict Mypy516, Pylint10), 775 unit + 1 Windows skip, 115 quality probes, 410 real integration, coverage93.50%, 130 frontend tests + static/build, contracts/security/repository checks, no product import cycles302. Final exact-head upgrade and remote mandatory CI remain to be observed after publishing evidence commit.
- User supplied integration decision: update existing PR29 branch; do not merge. No additional approval menu applies.
