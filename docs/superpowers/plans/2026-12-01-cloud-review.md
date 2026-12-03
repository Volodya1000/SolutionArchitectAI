# PR 35 review implementation plan

**Goal:** Address the independent review of revision 949884a on the existing
`codex/cloud-llm-support` branch; push and verify CI without merging.

**Architecture:** Reuse Config YAML validation and outgoing LLM contracts. Keep
Application/Domain unchanged. Use Compose's project naming, port interpolation
and base configuration for management; explicitly opt into transport preparation.

**Spec:** User's independent review, sections 1–13, in this task.

## Constraints and review focus

- Preserve shared HTTPX lifecycle, TLS, opt-in transport and BuildKit secrets.
- Never change source permissions or expose rejected YAML through staged files.
- Reject symlinks and redact external errors, including invalid proxy credentials.
- Management must work with absent/broken external transport and configuration.
- Compose project names must isolate mutable images as well as storage/networks.
- Smoke requires valid typed API output and successful terminal stream completion.
- No real Gemini calls in CI; use fake-llm for isolation and ordinary tests.

## Task 1: Launcher and Compose

Files: `tools/cloud_compose.py`, `docker-compose.cloud.yml`, `docker-compose.yml`,
`backend/tests/unit/test_cloud_compose.py`.

- [x] Add failing tests for private/rejected YAML, symlinks, preparation failures,
      proxy errors, management, argument forwarding and child exit/launch errors.
- [x] Replace source chmod with a validated isolated snapshot. Reuse `read_yaml`
      and `validate_keys`; reject source and staging symlinks using no-follow opens.
- [x] Require explicit `--transport` for preparation and the cloud overlay; pass
      other arguments unchanged to base Compose. Apply overridable cloud ports in
      either mode. Let Compose derive project name and project-specific image tags.
- [x] Run targeted tests, Compose config checks and controlled negative checks.

## Task 2: Typed live smoke and transport lifecycle

Files: `tools/llm_smoke.py`, `backend/src/solution_architect_ai/di/extraction.py`,
`backend/tests/unit/test_llm_smoke.py`, `backend/tests/unit/test_di_providers.py`.

- [x] Add failing tests for terminal stream reasons, partial/failed streams,
      malformed HTTP responses, typed reporting and invalid diagnostic budgets.
- [x] Validate the minimal response with strict Pydantic models. Replace generic
      result kwargs with one small typed result model. Use configured output/service
      budgets and verify an input budget remains.
- [x] Bind existing `StructuredModel` in DI; inject it and `ResponseDecoder` into
      smoke, removing private workflow access. Preserve shared client ownership.
- [x] Run targeted tests and negative checks; check exceptional APP-scope exit.

## Task 3: Acceptance and publication

Files: deployment documentation, CHANGELOG, dated evidence report, PR body.

- [x] Run two fake-llm Compose projects with distinct ports/data; verify database,
      Git/FileStorage and image isolation, then stop one with broken transport.
- [x] Run minimal live Gemini HTTPX/status/streaming/structured checks and an HTTP
      workflow with durable history after recreation; record provider limitations.
- [ ] Update reproduction commands and evidence, run requested fast/full gates,
      review the diff, commit, push and inspect all Actions at the final SHA.
