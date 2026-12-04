# ArchitectureDesignAgent Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans for orchestration and superpowers:dispatching-parallel-agents for independent modules. Track deliverables with checkboxes.

**Goal:** Deliver the two functional increments requested by PR #32: persisted chat proposal review (6A), then exact atomic acceptance and separate publication (6B).

**Architecture:** Reuse task authorization, immutable architecture revisions, SourcePinService, structured generation and PlantUML. The model emits a bounded intent; Application builds and validates the candidate without changing drafts. PostgreSQL owns proposal lifecycle and replay; acceptance appends exactly the reviewed candidate under SQL and Git ref locks.

**Tech Stack:** Python 3.13, Pydantic 2, FastAPI/Dishka, SQLAlchemy/PostgreSQL, Git CLI, React/TypeScript, pnpm 12.

**Spec:** `docs/technical/pr6-codex-task.md` and `docs/technical/pr6-architecture-proposals.md`.

## Global Constraints

- Base main: `859d118b5eb81a1956a5189378915809e72eeb57`; inspected predecessor: `53f5d4e6f15d628f582bdc0521c377c0df1034b3`.
- Separate 6A and dependent 6B PRs. No merge.
- Actor, workspace, repository and ref come from server authorization. Never trust client scope.
- Preview performs no draft append, registry registration or Git write.
- UUIDv5 assignment identity: `component-responsibility/v1/<lowercase requirement UUID>` in task namespace.
- No model-provided patches, commands, full records, paths or tool calls. No hidden LLM fallback.
- Common capacity, ExecutionBudget/deadline and strict decoder remain authoritative.
- Preserve existing checkpoint contracts, provenance, check/approval separation and manual model content.
- Real-model acceptance stays open until real evidence and an architect verdict exist.

## Review Focus

- A valid citation from another requirement cannot justify the selected requirement.
- A completed start/decision replay must survive later draft and HEAD changes.
- Cancellation or restart must prevent a late response from reviving a finished attempt.
- The assignment must remain idempotent after encode/Git/decode.
- An independent Git writer must be excluded until the accepting SQL transaction commits.

## 6A

- [x] **Pure proposal core:** create bounded internal schema, versioned prompt, context aliases, ArchitectureDesignAgent, deterministic candidate/diff/review digest and guarded Decision insertion. Target tests: reuse/create, needs_input, references/quotes, owner invariant, assignment identity, full before/after, provenance and no base mutation.
- [x] **Persistence and use case:** add proposal/replay tables and migration, typed inbound/outbound contracts, scoped store, preflight of current draft/HEAD/imported analysis and actual pins, durable claim before generation, cancellation/recovery and reject/revise transitions. Test task/chat isolation, replay, stale input and immutable payload.
- [x] **API and DI:** task-scoped read/write factory/dependencies, choices/start/read/index/cancel/reject/revise endpoints; retain long model execution outside SQL and Git locks. Generate OpenAPI and TS/Zod contracts.
- [x] **Chat UI:** explicit picker with requirement revision/quote confirmation, durable message index, proposal card with sources/alternative/full diff/status, rejection and parent-linked revision. Tests verify visible actions/history/error recovery and normal chat.
- [x] **Reproduction:** isolated idempotent demo preparation, fixed nine-case semantic evaluation inputs before prompt tuning, fake-LLM path and opt-in real-model runner. Record limitations honestly. Update Unreleased and documentation. Run targeted/static checks and open 6A PR.

## 6B

- [x] **Ref guard:** outbound read-only ref-transaction guard backed by Git `update-ref --stdin` start/verify/prepare; test independent writer exclusion and release.
- [x] **Atomic acceptance:** authorize, replay first, revalidate sources/context/expected old/candidate, acquire repository lock and SQL locks in publication order, hold ref guard through SQL commit; append valid V+1 and save receipt/lifecycle atomically. Test rollback, replay and races through fresh sessions.
- [x] **Accepted card:** enable exact review-digest acceptance and recover pending commands after reload; show pinned draft/diagrams and separate existing publication command with persisted operation ID/reason. Verify publication replay and historical/new manifests.
- [x] **Delivery:** real-adapter/browser checks where infrastructure is available, independent whole-branch review, document observed checks and open dependent 6B PR. Do not claim human/model acceptance without evidence. Delivered as draft PRs #33 and #34; real-model/human acceptance remains open.

## Verification

Use targeted pytest for each changed invariant and relevant integration tests for persistence; `tools.quality backend-static`, frontend lint/typecheck/targeted Vitest/build, `api:generate` and `api:check`. Follow AGENTS.md test-level policy. GitHub Actions remains the merge gate. Report any unavailable infrastructure or local-model endpoint explicitly.
