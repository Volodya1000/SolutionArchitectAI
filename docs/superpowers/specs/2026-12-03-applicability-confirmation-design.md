# Proposal applicability confirmation

The owner approved implementation in Sentinel_93c50683b924819193eec8eadfd95c44.
This implements the explicit architect step proposed in the scope audit; it does
not reopen model evaluation or the wider accepted-decision revision workflow.

## Approach

Use one server-owned applicability record on the existing proposal, with the
existing task write authorization, immutable sources and proposal lock order.
An imported Model/CheckResult or model response cannot author this record.
Generic CheckResult flags alone are insufficient because draft JSON is editable.
A new global policy engine or free-text classifier is unnecessary.

The server lists every ambiguous additional CONSTRAINT/NON_FUNCTIONAL and every
mandatory documentary rule whose applicability is not formally known. Known
formal rules remain enforced and cannot be overridden. The human explicitly
chooses applicable / not applicable / unresolved for every row. Applicable rows
also need complete current verified rationale citations and a separate human
acknowledgment of semantic sufficiency. Quotes do not certify an SLA.

The snapshot binds proposal/task/workspace, the exact response and selected
requirement/component or proposed assignment, view/request/roles/provenance and
the complete frozen model catalogue. It uses server-computed digests, never
client-selected coverage. Inaccessible source evidence blocks the entire action
without returning protected contents. Missing, duplicate, mismatched or new rows
cannot be silently cleared.

## Persistence and transitions

Add one nullable JSON text column to the proposal. Only the review endpoint can
write the typed record, including actor/time, operation ID, snapshot and every
row. It recomputes the original response preview without changing model output.
The current base, complete snapshot and proposal are checked again under the
repository/workspace/draft/proposal locks before atomically replacing the review
and resulting candidate. Replays retain command identity. Acceptance reproduces
the review and candidate both before and inside the append transaction.

A resolved review adds a documentary CheckResult to the candidate as an audit
record; the trust anchor remains the server proposal record. Publication checks
that any such certificate and its assignment belong to an accepted server record
and that the selected model is the exact accepted candidate. It rechecks under
the publication locks and when freezing the recipe. Post-acceptance edits make
the certificate stale and block publication; this change does not silently
re-approve edited or reassigned accepted decisions (the excluded PR7 workflow).
An unchanged formal straight-through proposal needs no new confirmation.

## UI

An explicit review action in the ordinary proposal card shows the selected target,
original rationale, each ambiguous record/revision/source and mechanical support
status. The user chooses all rows, confirms semantic review for applicable rows,
then explicitly saves this exact catalogue review. Missing support still leaves
needs_input. Ready, atomic acceptance and separate publication remain distinct.
The saved actor and time are visible; old or inaccessible snapshots require a
refresh/new proposal and never imply approval.

## Verification and integration

Use pure tests for coverage, revision/role/target/provenance invalidation and the
three archived DR-06 payloads. Real assembled HTTP/PostgreSQL/Git tests cover
authorization, replay, cross-task access, stale races and publication. A browser
test covers review → ready → atomic acceptance → separate publication with a
fake generator and real persisted sources. No paid/live inference.

Merge latest main into the feature ancestry without rebase/force, retaining #33
and #35. Do not merge the PR or retarget it without parent coordination. Preserve
historical archives and report exact final CI and intended-target proof. The
parent arranges the independent final review.
