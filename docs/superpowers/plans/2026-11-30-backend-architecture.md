# Backend architecture implementation plan

> **For agentic workers:** use superpowers:executing-plans and dispatching-parallel-agents for independent components. Track checks below.

**Goal:** implement the user-supplied SolutionArchitectAI backend architectural refactor on `codex/pr4b-git-publication`, preserving HTTP, durable digests and checkpoints.

**Architecture:** Presentation consumes only services, inbound models/ports and errors. Application owns business decisions and workflows; outbound ports isolate retry, decoding and execution. Infrastructure owns technical execution; DI composes it.

**Tech Stack:** Python 3.13, Pydantic, FastAPI, Dishka, SQLAlchemy, LangGraph, Tenacity; locked uv dependencies.

**Spec:** user task sections 1–19 in this session; baseline `c764ecf44bcffdb587b85058ab0587c2c09ab941`.

## Global constraints

- Preserve serialization, prompt versions/digests, source identity and checkpoint string identifiers.
- Preserve shared generation concurrency, cancellation, durable budgets and task/workspace/repository isolation.
- No weakened lint, typing, import contracts or coverage thresholds; no legacy import facades.
- No merge; work in isolated branches and integrate commits.

## Review focus

- Retry predicate mutations at the final attempt must not consume budget for an unissued request.
- A persisted partial chat response must prevent regeneration and duplicate text.
- Explicit resume permission differs from completion with unresolved mandatory contradictions.
- Process shutdown differs from user cancellation; all spawned tasks/resources must be joined.
- Model moves must not change public schemas or historical digest algorithms.

## Task 1: Public application boundary (A)

- [x] Audit all models/protocols and split mixed modules by actual consumers, without duplicating records.
- [x] Move helper services, agents/context/prompts/validation/workflows to internal; update every import.
- [x] Write and observe failing tests for a direct-import allowlist, including new packages, relative/alias/TYPE_CHECKING imports, all Presentation modules, allowed transitive imports and unrestricted DI.
- [x] Implement a custom import-linter contract integrated into the existing quality invocation.
- [x] Thin chat routes through ChatService; move routers and error handling into Presentation; retain architecture read/write Depends and authorization.
- [x] Verify unit tests, strict typing and exact OpenAPI equality.

## Task 2: Generation mechanisms (B)

- [x] Replace GenerationPolicy.retrying with pure settings and outbound RetryExecutor; implement Tenacity backoff/jitter/Retry-After in Infrastructure.
- [x] Separate response decoding/schema validation from application correction/evidence policies and prompts; introduce typed technical execution/decoder ports.
- [x] Exercise retries, exhaustion, partial chat failure, cancellation, strict JSON, corrections and token/context budgets.
- [x] Update DI and forbid Application importing Tenacity.

## Task 3: Workflow versus execution (C)

- [x] Extract pure ExtractionStage/transition/continuation decisions with tests, preserving cycle/checkpoint/HITL semantics.
- [x] Leave graph state validation, Command/interrupt translation and execution in LangGraph adapter.
- [x] Split chat/extraction workflows from polling/task lifecycle/heartbeat workers, move semaphore to Infrastructure, retain a single shared capacity.
- [x] Audit newer publication background execution and ScopedArchitectureFactory; move application decisions out of composition.
- [x] Exercise workflow, worker lifecycle/concurrency and real PostgreSQL/LangGraph recovery integration.

## Task 4: Acceptance (D)

- [x] Review all DI providers and architecture contracts; check cycles and stale imports.
- [x] Run required backend static checks and unit/integration suites, record actual outputs and limitations.
- [x] Compare OpenAPI before/after and measure direct Presentation imports.
- [x] Update AGENTS.md, one canonical architecture document and CHANGELOG.
- [x] Independent final review, address material findings; commit and publish a reviewable PR without merge.

Execution evidence: [acceptance report](../../technical/backend-refactor-verification.md). Final application/adapter/unit/quality and PostgreSQL integration suites passed; no merge performed.
