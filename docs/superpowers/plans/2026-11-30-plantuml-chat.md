# PlantUML in task chat implementation plan

**Goal:** Open two views of an immutable runtime model in ordinary chat without an LLM.

**Spec:** PR 5 in `docs/technical/pull-request-roadmap.md`, merged specification #30,
and the implementation request. Implementation is already authorized by the request.

**Architecture:** Reuse task authorization, `ArchitectureService.get(version)` and
`ArchitectureHistoryService.read_revision(full_sha)`. A pure projector emits one
versioned light profile and an ID manifest. A bounded HTTP adapter obtains and
sanitizes SVG from the existing sandboxed PlantUML service. Store both artifacts
and the exact input pin beside an ordinary assistant message, independently of runs.
Reopening and downloading recheck task and revision access, never resolve HEAD.

## Constraints and review focus

- Preserve #24 publication and runtime/domain contracts; no documentary fixture edits.
- Distinct instance, object and relationship IDs; opposite flow/call directions.
- Reject invalid snapshots, wrong digest, foreign task and unavailable revision.
- Treat every label and renderer response as untrusted; bound time and bytes.
- Preserve message order under concurrent chat writes and retain old artifacts.
- Keyboard accessible zoom, search and downloads; explicit light canvas in all themes.

## Tasks

- [x] Projector: add pure tests for exact nodes/edges, identity, directions,
  Russian labels, deterministic output and malicious labels; run RED, implement,
  run targeted unit tests GREEN.
- [x] Backend: add projection DTOs, renderer/store protocols, bounded adapter,
  task-scoped service, immutable diagram storage and routes. Exercise real
  PostgreSQL/Git/PlantUML and failure paths; verify reads preserve model/head.
- [x] Chat: add revision/view picker, persisted cards, zoom, manifest search and
  artifact downloads. Generate API contracts. Add component and real E2E coverage.
- [x] Delivery: reproducible runtime demo using supported import/commands/publication,
  screenshot and documentation/changelog; relevant quality gates, review, one PR,
  inspect actual GitHub Actions. No merge.

Shared interfaces: projector result feeds renderer and stored diagram; stored
diagram DTO feeds generated frontend contracts. Source pins are validated by the
service on creation and replay. No publication writer depends on visualization.

Independent review completed against 972a600. Corrective checks cover ordinary chat
turns with diagrams before and after enqueue, standalone SVG provenance, UTF-8/depth
and paint allowlists, retained revision selection, literal labels, association semantics
and diagram-index recovery. Historical choice queries read metadata only. Browser
mutation is guarded to an explicitly prepared disposable runtime.
