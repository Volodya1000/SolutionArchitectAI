# PostgreSQL checkpoint upgrade verification

The opt-in [upgrade harness](../../tools/checkpoint_upgrade/run.py) executes the
historical application and PR29 application in separate processes and checkouts,
using the same real PostgreSQL database and immutable document files. It creates
checkpoints only with historical code at
`c764ecf44bcffdb587b85058ab0587c2c09ab941`, then resumes those exact thread IDs with
the new graph. The historical checkout must have no tracked changes.

The harness reuses the repository's SQL/file integration helpers and deterministic
OpenAI-compatible fake model. Only the harness's imports are translated to the
historical module names, including `GraphState`; historical product files are
never patched, copied into the new backend, or imported by the new process.
Provenance files assert that each graph/state class came from its own checkout.
Every snapshot uses `AsyncPostgresSaver`; initial new-process state must equal the
historical persisted snapshot before any continuation occurs.

## Reproduce

Use a dedicated disposable database ending in `_test`. PostgreSQL and localhost
port 55440 (the fake model) must be available. Run from the new checkout root:

```bash
git worktree add --detach ../saa-checkpoint-old c764ecf44bcffdb587b85058ab0587c2c09ab941
docker run --detach --rm --name saa-checkpoint-upgrade \
  -e POSTGRES_USER=upgrade -e POSTGRES_PASSWORD=upgrade \
  -e POSTGRES_DB=upgrade_test -p 127.0.0.1:55439:5432 postgres:18
export SAA_DATABASE__HOST=127.0.0.1 SAA_DATABASE__PORT=55439
export SAA_DATABASE__USER=upgrade SAA_DATABASE__CREDENTIALS__PASSWORD=upgrade
export SAA_DATABASE__DATABASE=upgrade_test
uv run --locked --project backend python tools/checkpoint_upgrade/run.py \
  --old-checkout ../saa-checkpoint-old --evidence-dir /tmp/saa-checkpoint-evidence
```

Wait for PostgreSQL readiness before running. The evidence directory must be new.
The command migrates with old code, seeds all five scenarios, exits that process,
migrates with new code, then resumes in a fresh process. It clears inherited
application settings except database connection fields and uses only the local
fake model. The database and evidence remain available for inspection. Stop the
example container with `docker stop saa-checkpoint-upgrade` when finished.
This specialized upgrade check is optional and adds no mandatory CI infrastructure.

## Executed evidence

On 30 November 2026 all scenarios passed against PostgreSQL 18.7. The exact old
and new commits, operation IDs, thread/run IDs and counters are recorded in
[the evidence report](checkpoint-upgrade-evidence.json). Both versions used the
unchanged dependency lock: LangGraph 1.2.24, PostgreSQL saver 3.2.1, psycopg 3.3.9,
SQLAlchemy 2.1.9. No paid model calls occurred.

| Scenario | Historical state                                               | New outcome                                                    | Requests old → new | New HTTP calls                 |
| -------- | -------------------------------------------------------------- | -------------------------------------------------------------- | ------------------ | ------------------------------ |
| A        | One of three extraction parts saved; next node `extract`       | Completed all three                                            | 1 → 4              | 2 extraction + 1 clarification |
| B        | `waiting_input`, genuine `wait_input` interrupt                | User answer preserved; completed cycle 0                       | 3 → 3              | 0                              |
| C        | Confirmed unresolved mandatory conflict, interrupted           | Answer retained, independently rejected; still `waiting_input` | 3 → 4              | 1 mandatory review             |
| D        | Completed checkpoint                                           | Completed without duplicate work                               | 2 → 2              | 0                              |
| E        | Checkpoint cycle 0; rejected assumption opened durable cycle 1 | Clarification-only cycle 1 completed                           | 3 → 3              | 0                              |

Assertions cover original operation/thread identity, exact retained part payloads,
requirement IDs and source evidence, question identity/revisions, human decisions,
completed cycles, resume versions and acknowledgements, persisted request budget
and released active-time accounting (monotonic and deadline-bounded; exact elapsed time is not proven). Scenario A compares actual old/new extraction
request source texts and requires exactly the remaining two extraction calls.
Scenario C requires the unresolved mandatory question to block completion even
after a submitted answer. Scenario E retains the old decision and completed cycle.
Each new run executes twice; the second execution adds no HTTP requests, parts,
question revisions, decisions or completed cycles. Answer and start commands also
replay idempotently, including answers replayed after graph continuation.

Full generated evidence includes `seed.json`, `resume.json`, per-phase HTTP call
records, class provenance and executed harness copies. `report.json` records the
tested new SHA and whether its checkout was dirty. The committed report comes
from a clean checkout. Re-run after further product changes; this proves the
specified baseline/refactor upgrade, not arbitrary dependency or schema upgrades.
No product compatibility shim or persistence migration was necessary: persisted
stage names and primitive channel fields remained compatible across the moved
state type and extracted workflow orchestration.

## Recheck after model and context changes

The December backend-invariants work reran the exact historical SHA against both
unchanged `main@3f746ff` and the refactor. Both stop scenario A with
`model_profile_changed`, retaining one of three parts and the original single
request. Scenarios B–E are not claimed as passed by these interrupted runs.
See [the comparison](evidence/backend-invariants/checkpoint-comparison.json).
The November result above applies to its recorded new SHA, not to these versions.

The harness now translates moved DI imports and compares raw extraction snapshot
JSON in addition to checkpoint values. Initial read comparison materializes
new optional DTO defaults and excludes only computed current-pipeline metadata;
raw SQL JSON, checkpoint channels, parts and revisions still compare exactly.
Profile guards and continuation assertions remain active. Resuming an old partial
extraction with a different LLM profile is not forced by the harness.

Independent review strengthened the assertions: scenario A compares every saved
historical requirement, ID and source evidence with the final merged result;
scenario C requires exactly one actual `clarification_review` request and its
persisted unresolved verdict, retained confirmed assessment and submitted answer.
Exact old/new resume versions are B `0→1`, C `0→2`, E `2→3`, with the submitted
resume intent retained and acknowledged. Twenty-one targeted mutations of recorded
verifier inputs were rejected, including dropped results/evidence, skipped review,
changed verdict/answer data, missing intent and arbitrary version inflation.
