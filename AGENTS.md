# Instructions for Codex agents

## Repository state and scope

- PR 1 supplies the backend, React frontend, local Compose runtime, and chat tests alongside the specifications. Frontend dependencies require `frontend/package.json`.
- Follow [frontend architecture](docs/technical/frontend.md) and [quality/testing plan](docs/technical/quality-and-testing.md). Applicable PR 1 checks are configured in `.github/workflows/quality.yml`; later-stage checks remain planned. Run the checks before claiming they pass.
- Do not merge a task branch or an AI proposal without the user's authorization.

## Frontend package manager

- **Use pnpm 12 for the frontend.** When creating `frontend/package.json`, set its `packageManager` to the **exact verified pnpm version**, commit `frontend/pnpm-lock.yaml`, and use pnpm consistently. Do not create `package-lock.json` or run `npm install` for the frontend.
- Use `pnpm install --frozen-lockfile` in CI; once the frontend exists, provide reproducible `lint`, `typecheck`, `test`, and `build` scripts. On Windows PowerShell, `pnpm.cmd` avoids PowerShell script execution-policy issues.
- The developer has Node.js 26.13.1 and pnpm 12.21.0 installed (19 November 2026). This is **not** proof that all selected frontend dependencies pass integration checks; choose/pin the CI Node major after the first actual frontend smoke. The original library evaluation planned Node 24 LTS.
- Backend Python dependencies are managed with **uv**, independently of the frontend.

## Multiple agents, worktrees, and disk space

- When agents work concurrently, give each a separate Git worktree/branch; never share or edit one worktree's `node_modules` from another. A conventional checkout plus sibling worktrees is sufficient; a bare Git clone is not required.
- pnpm can reuse a package store across worktrees. Efficient hard-link deduplication requires the store and the worktrees to be on the same filesystem. By default pnpm can choose a per-drive store; `pnpm store path` run from `C:\Windows\system32` is not evidence of the store path used by a project on D:.
- **Never move, delete, clean, or reconfigure the developer's global pnpm store/caches without explicit authorization.** Do not hardcode local absolute paths in repository configuration.

## Quality gates

- Use type-aware ESLint, architectural import contracts, cycle checks, complexity/depth limits, React Refresh validation, Prettier, strict TypeScript, Vitest, and the planned Playwright coverage as documented.
- Add actionlint, yamllint, markdownlint-cli2, and carefully configured typos checks as part of repository CI implementation, without removing the existing PDF workflow. No real paid LLM API calls are required in ordinary PR CI.
- Project-wide quality gates run independently of Git hooks; the optional pre-commit configuration checks architecture imports. Use independent `tools.quality` commands voluntarily; GitHub Actions is the mandatory quality barrier before merge.
- Add explicit types to handwritten backend source, migrations, tests and `tools/`: parameters, returns, assignment targets, attributes and constants (`Final` where appropriate). Keep `Any` and unvalidated boundary values out of application code. Respect syntax limits for Enum members, comprehensions and pattern bindings; use existing Ruff/Mypy gates and review local annotation coverage.
- Update the root `CHANGELOG.md` under Unreleased for significant user-facing or technical changes. Do not invent a release version before a release.

## Test execution policy

- Run the smallest relevant set of checks that provides sufficient confidence in the current change.
- Do not run the full test suite after every modification.
- Do not run frontend checks for isolated backend changes, or backend checks for isolated frontend changes.
- Do not start PostgreSQL, Docker Compose, Playwright, or other external infrastructure when testing pure business logic.
- Prefer targeted tests during implementation and debugging.
- Expand verification scope when changing shared contracts, architecture, persistence, cross-component behavior, or common infrastructure.
- Do not repeat successful expensive checks unless subsequent changes can invalidate their results.
- Do not execute the full local CI-equivalent suite merely to create a commit or push a branch.
- Commit and push intermediate changes freely.
- Use GitHub Actions as the authoritative mandatory verification mechanism before merge.
- Never claim that an unexecuted check has passed.
- Do not weaken assertions, lint rules, architectural contracts, or coverage thresholds to obtain green CI.
- Do not add integration tests when the same regression protection can be achieved through a reliable unit test.
- Prefer testing observable behavior over implementation details.
- Do not test prompt quality by asserting words, sentences, or instruction order
  in production prompts. Test validation, context selection, budgets, persistence,
  and message trust boundaries through observable behavior. Use independent model
  evaluations for semantic prompt quality; synthetic input text may be checked
  when verifying that transport preserves supplied data.
- Do not spend time producing extensive verification reports when a concise summary of executed checks and remaining risks is sufficient.

Choose the cheapest trustworthy level: pure unit test, adapter/component test,
real PostgreSQL/Git/FileStorage integration, then E2E when no simpler level suffices.
Keep business-rule boundary combinations at the cheapest level; integration tests
own real external behavior and representative cross-component scenarios.

The DX, CI and test-architecture initiative in PRs 25–27 is complete. Do not reopen
broad test refactoring or CI optimization solely to reach earlier timing targets.
Optional follow-ups are recorded in the quality plan; prioritize the agreed
functional roadmap and start a follow-up only for an explicitly scoped need.

## Backend naming and structure

- Prefer names that explain the object or action without surrounding context:
  `files_storage`, `document_parser`, `staged_file`, `requirements_extraction_agent`.
  Avoid generic dependency names such as `files`, `parser`, `agent` or `parts`
  when the domain meaning is otherwise unclear.
- Name classes and modules after their responsibility (`DocumentService`,
  `ExtractionContextBuilder`, `StructuredOutputGenerator`). Use verb-and-object
  method names such as `get_parsed_document`, `get_upload_operation`,
  `recover_uploads` and `attach_document`.
- Name interface modules `*_protocols.py`, rather than `*_ports.py`. Group related
  models, errors, prompts, protocols, agents, validation and workflow phases into
  focused packages as the layer grows. Avoid packages containing only a trivial file.
- Keep use-case orchestration in application services and database access in
  persistence stores. A service coordinating storage and parsing is not a repository.
- Prefer `StrEnum` for repeated domain statuses, actions, error codes and stable
  protocol values. Preserve wire representations and use literals for Pydantic
  discriminators where required.
- Prefer typed dataclasses, DTOs and `TypedDict` for fixed-shape data. Keep
  unstructured JSON mappings at serialization and integration boundaries. Use
  dictionaries for genuinely dynamic keys and framework contracts.
- Prefer composition over flat DTOs with many mutually dependent optional fields.
  Preserve established public contracts through explicit mapping when practical.
- Avoid unvalidated `model_copy(update=...)` for business state transitions. Use
  validated constructors or typed immutable transformations.
- Keep pure transformations outside orchestration services. Inject dependencies
  through the Composition Root instead of accessing nested service internals.
- Use comments and docstrings to explain constraints, invariants and rationale that
  the code cannot express clearly. Remove explanations that merely restate code.
- Retain explicit local annotations, including obvious assignment types; the user
  confirmed this preference during the PR 2 review. Annotate asynchronous generators
  with `AsyncGenerator`, and iterator inputs/contracts with `AsyncIterator` as appropriate.

## Test quality

- Optimize regression protection, refactoring resistance, feedback speed and
  maintainability. Coverage diagnoses gaps; it does not prove assertions are useful.
- Test one observable behavior or invariant with clear Arrange-Act-Assert sections.
  Multiple assertions and state transitions are appropriate for one guarantee.
- Give external contracts independent expected values. For complete collections,
  check exact records, cardinality, uniqueness and association with their IDs;
  use distinct values for fields that must remain distinct.
- Prefer real domain objects and pure functions. Put doubles at meaningful external
  boundaries; do not reproduce business algorithms in fixtures or MSW handlers.
  Test persistence on PostgreSQL and verify durable writes through a fresh session
  or public API. Preserve independent transactions for concurrency and recovery.
- Use assembled `create_app()` routes in HTTP tests; never repair production
  registration inside a test. Validation must fail for the named field or condition.
- Assert visible frontend behavior and accessible controls, not CSS wrappers or
  query-cache keys. Verify actual layout requirements in Playwright.
- Exercise equality, empty/duplicate collections, ordering, retries, cancellation,
  interrupted work and idempotency where meaningful. Isolate persisted state and
  ambient configuration; deterministic suites must not contact real model endpoints.
- Demonstrate a regression test failing for the faulty behavior and passing for the
  fix. Use reversible targeted mutations for weak assertions; restore all temporary
  defects before final checks. A targeted experiment is not a repository mutation score.
- Keep tests and helpers strictly typed and scenario data visible. Do not import
  another test module or `conftest`. Product code must not import test infrastructure.
  Do not weaken assertions, lint rules or coverage thresholds to obtain green CI.
- Consult [the quality plan](docs/technical/quality-and-testing.md) for examples,
  gate scope, PostgreSQL isolation and justified exceptions. Do not impose mechanical
  bans on all mocks, loops, SQLAlchemy imports, identity checks or multiple assertions.

## Backend architecture contracts

- Follow [backend architecture](docs/technical/backend-architecture.md), the canonical description of layer responsibilities, workflows and execution boundaries.
- Presentation imports Application only through `services`, `models.inbound`, the neutral `models.dto` base, `protocols.inbound` and `errors`. Put HTTP endpoints in `presentation/routers` and FastAPI dependency resolution in `presentation/dependencies`. Use task-scoped read/write Depends for architecture services. HTTP error translation belongs to Presentation.
- Inbound ports/models describe public operations. Outbound ports/models describe dependencies consumed by Application. Internal agent models, prompts, context, policies and workflows belong in `application/internal`; helper components do not belong in public `services`.
- Keep source identity, source-pin validation, budgets, retry eligibility and extraction/HITL transition decisions in Application. Keep Tenacity, JSON decoding, SDK calls, semaphore capacity, polling and background task lifecycle in Infrastructure. Share generation capacity between chat and extraction.
- DI is the Composition Root and may import internal Application components. Keep application decisions out of factories and SQLAlchemy out of Application. Preserve task/workspace/repository authorization.
- `backend/.importlinter` enforces layer directions, SDK bans and the direct Presentation allowlist, including TYPE_CHECKING imports. New private Application packages are forbidden automatically. Run the existing `tools.quality backend-static` gate; pre-commit configuration uses the same import-linter command. Do not add broad ignore lists to pass it.

## Application public interface

- Follow [backend architecture](docs/technical/backend-architecture.md). Public Application components are defined by operation responsibility and actual consumers, not directory placement alone.
- Presentation imports Application only through services, inbound models/protocols, the neutral DTO base and public errors. Configure boundaries with `allowed_imports` in `backend/.importlinter`; do not hardcode layer names in contract Python. New target packages are private unless explicitly allowed; use exact dotted package boundaries.
- Do not intentionally re-export internal or outbound Application components through public packages, including explicit `as` aliases, `__all__`, `__init__.py` and module forwarding. Public service constructors may use these dependencies for DI; expose public operations and DTOs to Presentation instead.
- `AllowedImportsContract` checks direct module edges through Grimp, including relative and TYPE_CHECKING imports. Mypy explicitly uses `implicit_reexport = false` to catch accidental symbol reexports; Ruff rejects wildcard imports. Explicit reexports, module attribute access and dynamic forwarding require code review; there is no custom symbol-origin analyzer.
- Keep server `ActorContext` and authorization flags internal. Keep HTTP-only error/health response models in Presentation. Domain value objects such as immutable `ParsedDocument` may intentionally be public operation results; avoid duplicate DTOs or superficial reexports.
- When checkpoint contracts change, run the opt-in [real PostgreSQL upgrade check](docs/technical/checkpoint-upgrade.md) against the exact documented historical SHA and record the tested new SHA. A historical-shaped checkpoint produced by the new graph does not prove version compatibility.
