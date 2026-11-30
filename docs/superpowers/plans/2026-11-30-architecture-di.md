# Architecture DI Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Refactor the eight draft/analysis endpoints in existing PR #24 without changing HTTP contracts, authorization or transactions.

**Architecture:** Explicit FastAPI read/write dependencies use `@inject` and Dishka factory protocols. They yield a typed service awaitable, closed on dependency exit, so the endpoint resolves it only after FastAPI validates all request input. A frozen task context in the composition layer authorizes once and supplies both draft and analysis services. Operations use their service's bound task identity; analysis receives the draft service through its constructor.

**Tech Stack:** Python 3.13, FastAPI 0.165.0, Dishka 1.10.1, PostgreSQL, uv, pnpm 12.21.0.

**Spec:** User-supplied “Рефакторинг DI и Architecture API”, sections 1–9.

## Global Constraints

- Update `codex/pr4b-git-publication` and existing PR #24; do not merge.
- Preserve Workspace/Repository isolation, actor permissions, reconciliation write protection, error responses and session lifetimes.
- Keep task services local to dependency resolution and retain the stateless APP factory.
- Do not refactor publication endpoints; report identical patterns there.
- Retain explicit annotations and all existing quality gates.

## Review Focus

- Concurrent task requests must retain distinct identity, content and revisions.
- Read-only actors must read successfully and receive 403 for every draft/analysis write.
- Reconciliation must block writes while preserving reads.
- Malformed and absent task IDs must preserve 422 and 404 responses.
- Moving path parameters into dependencies must preserve OpenAPI semantics; generated parameter arrays may change order.
- Invalid operation input must retain 422 precedence over task/permission/reconciliation errors.

### Task 1: Bound application services and shared composition

**Files:** `di/architecture.py`, `application/services/architecture_service.py`, `application/services/architecture_analysis_service.py`, consumers in history/base services and tests.

**Interfaces:** Factory protocols stay unchanged. Draft `get(version=None, *, last_valid=False)`, `import_draft(command)`, `edit(command)`, `projection(view_id, version=None)` and analysis `import_analysis(command)`, `artifact(run_id, cycle, artifact)` use the authorized actor's task ID.

- [x] Add a real-container/PostgreSQL test exercising bound services across two tasks; run it before implementation to establish RED.
- [x] Introduce frozen `ArchitectureTaskContext(binding, actor, store_context)` and shared creation helpers. Inject the draft service into analysis, deriving its codec/store/actor from that dependency to avoid inconsistent constructor inputs.
- [x] Adapt all consumers and run the bound-service test to GREEN.

### Task 2: Explicit HTTP dependencies and behavioral coverage

**Files:** Create `presentation/dependencies/architecture.py`; modify both draft/analysis routers; extend integration tests.

**Interfaces:** `ReadArchitecture`, `WriteArchitecture`, `ReadArchitectureAnalysis`, `WriteArchitectureAnalysis`; all four dependency functions accept typed `task_id: UUID` and an injected factory, with `@inject`.

- [x] Verify concurrent HTTP reads/writes, missing/invalid IDs, read-only/reconciliation failures, analysis import/artifacts and scope isolation through assembled `create_app()` and real Dishka.
- [x] Replace manual factory calls in all eight endpoints with explicit dependency aliases.
- [x] Compare OpenAPI against the pre-refactor snapshot and committed frontend contract.
- [ ] Run existing and new unit/integration suites, strict static/architectural gates and required hooks; report environmental blockers without bypassing hooks.
- [ ] Update CHANGELOG and a concise technical report with duplication counts and adjacent findings; review, commit and push to existing PR only after gates pass.
