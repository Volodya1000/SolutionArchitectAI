# P03 Evidence Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Продолжить анализ после неверной цитаты без потери сохранённой работы.

**Architecture:** Existing retry commands enqueue the same LangGraph pending node.
Immutable SQL evidence-failure records support exact source rebinding and preserve
failed output. Successful clarification steps stay in the existing cache.

**Tech Stack:** Python 3.13, uv, PostgreSQL, LangGraph, React, pnpm 12, Vitest/Playwright.

**Spec:** [Design](../specs/2026-12-12-p03-evidence-recovery-design.md).

## Global Constraints

- Gemini: `gemini-3.1-flash-lite`, `json_text`, context 12288, output 6912; private backoff unchanged.
- No source validation weakening, new parser, P04 implementation, merge or developer data cleanup.
- Explicit backend annotations; Application owns source/eligibility decisions; SQL stays in Persistence.
- Existing two-command retry limit, cumulative request/correction/time budgets and operation replay remain.

## Review Focus

- A stale failure must not correct another window or a newer attempt.
- Identical text in another document/version must not qualify as a correction.
- A lost HTTP response/restart must preserve the exact accepted correction and receipt.
- A second invalid source in the same payload must prevent partial acceptance.
- Source correction validates text identity and must not accept requirement semantics.

### Task 1: Reproduce and preserve evidence failures

**Files:** integration retry/cycle tests; clarification agent, review cache/store;
new inbound/outbound recovery models and SQL migration.

**Interfaces:** Preserve a failure record with public source details and private
validated payload JSON, step key, question/evidence indices and request count.

- [x] Add controlled adjacent-fragment failure and capture RED against base.
- [x] Save final invalid question payload and exact SourceRef without caching success.
- [x] Verify fresh-session reads and immutable records on PostgreSQL.

### Task 2: Safe bounded recovery

**Files:** retry models/policy/service/store, correction builder, DI and targeted tests.

**Interfaces:** `ExtractionRetry.source_correction` optionally specifies failure ID,
target fragment ID and reason. Availability exposes latest failure/source choices.

- [x] Add RED for corrected binding, uncorrectable quote and source/version/task rejection.
- [x] Rebuild the exact step context, validate the entire corrected payload and map questions.
- [x] Atomically save corrected cache step, audit and existing queued receipt.
- [x] Exercise retry-only success/rejection/limits, concurrency/replay, source loss/change,
  restart and exact retained IDs/results/answers with real PostgreSQL/LangGraph.

### Task 3: Reviewable user interface

**Files:** OpenAPI/generated contracts; extraction retry hook/panel; failed-review E2E.

**Interfaces:** Server admission and exact source choices control actions; existing
pending-command persistence preserves optional correction body.

- [x] Generate API contracts; add failing visible-behavior component checks.
- [x] Show stage/progress/candidate counts, source navigation, correction reason and retry.
- [x] Run focused Vitest, static/build and Playwright checks; inspect four viewport/theme frames.

### Task 4: Real-model evidence and delivery

**Files:** pilot-P03 evidence, roadmap, recovery documentation, UX register, CHANGELOG.

- [x] Run isolated A/C measurements with the unchanged private Gemini profile.
- [x] Separately run controlled recovery through the real app and record before/after/restart.
- [x] Record actual calls/parts/elapsed/results and compare with a conditional full-repeat lower bound from measured stages.
- [x] Run relevant static/contracts checks, commit/push, create one draft PR and attach it.
- [x] Obtain independent read-only review in its own worktree; fix confirmed findings.
Final HEAD, mandatory CI results and remaining risks are recorded in PR #79 after the last commit. No merge is authorized.
