# Live chat sketch acceptance

`capture.py` reads an existing saved sketch through the running product. It does
not mock HTTP responses or start model generation. Screenshots are direct browser
captures, with no image substitutions or post-processing.

Install Playwright Python in a separate virtual environment and use the system
Chromium executable. For a saved revision with a parent:

```bash
python docs/technical/evidence/chat-sketches/capture.py \
  --chat-url "$CHAT_URL" \
  --sketch-id "$SKETCH_ID" \
  --compare
```

The script checks image loading, page overflow, hidden technical identifiers,
keyboard zoom/reset, reopening the saved record, pair/overlay comparison and
keyboard movement of the comparison boundary. It captures the real UI at 1440 px
in light/dark themes and at 390 px in light theme. `browser-checks.json` records
measured image widths and compact scaling. Model/source correctness still needs
independent assessment of the saved graph and source evidence.

The optional helper depends on Playwright Python; it does not add that dependency
to the backend runtime or ordinary backend CI.

## Simulator captures · 11 December 2026

The four screenshots in `simulator/` show the actual integrated product running with the
local **fake-chat simulator** and synthetic source data. They establish UI
behavior and layout; they do not establish model quality on the user's PDF. The
chat title identifies the synthetic scenario, and the desktop header shows
`fake-chat`. No HTTP responses were mocked in the browser and no screenshot was
edited.

- [Desktop light](simulator/sketch-1440-light.png) and
  [desktop dark](simulator/sketch-1440-dark.png): saved variant 2 from the current
  draft, with technical details collapsed.
- [Mobile](simulator/sketch-390-light.png): legible horizontal sketch panning.
- [Comparison](simulator/sketch-comparison-1440-light.png): saved parent/revision
  overlay and keyboard-operable boundary.

Measured preview width is 695 px for a 556 px SVG in all three theme/viewport
checks. The smallest SVG font is 11 px, rendered at **13.75 px** in the preview.
Keyboard horizontal scrolling works; the page has no horizontal overflow at
1440 or 390 px. Light/dark image loading, enlarged-view keyboard zoom/reset,
centered dialog and reopening the same saved variant passed. Default rendered
text contains no UUID or SHA.

Both sketch types and a linked revision were submitted through normal UI
controls. A proposal from current-draft variant 2 was accepted (HTTP 202), then
reopened with its saved link back to that variant. The simulator requested
clarification for the chosen catalog requirement. A published snapshot from a
different base was rejected (HTTP 409), with the UI explaining how to prepare a
sketch on the current draft.

After the proposal-context fix, the saved proposal for the relevant R-01
requirement reached a stable ready state. Its changes assign sales ingestion
responsibility while preserving separation from user query serving. No ambiguous
applicability review or validation finding was shown. Normal UI acceptance
succeeded (HTTP 200); a fresh open shows draft 3 and retains the link to sketch
variant 2. Nothing was published to Git.

Cancellation with a controlled 1500 ms browser network-latency window preserved
the original command across reload. After the reported index-refresh race was
fixed, the exact scenario passed: retry reused the same operation, saved exactly
one result and displayed its sketch card immediately. The proposal's saved link
also reopened the selected variant. Screenshots were unchanged by this fix.

## Genuine local-model capture · 11 December 2026

[Actual data-flow variant 1](local-model/data-flow-v1-1440-light.png) shows the
saved output of `local-qwen3-4b-instruct-2507` through the running product. Its
source is draft 1 containing a verbatim excerpt from parts I–II of the supplied
document. Coverage is focused on department reference data; full-document
semantic acceptance remains separate.

The screenshot uses the normal enlarged-view controls at 200%. The entire
1134 × 486 px diagram fits inside a 1314 × 510 px canvas with no horizontal or
vertical clipping. The underlying SVG is 567 × 243 px; its smallest 11 px labels
render at 22 px. The dialog is centered within the 1440 × 1000 px viewport.
The visible UI contains no UUID or SHA, and the page has no horizontal overflow.
The image is an unmodified browser screenshot. Raw records, model output files
and provider traces remain private and are not included here.

## Current renderer · local simulator

[Readiness variant 2 in the chat card](simulator-current/readiness-v2-card-1440-light.png)
shows a fresh synthetic V1 → V2 sequence submitted through ordinary UI controls
in the named thread “Локальный симулятор · готовность справочника”. The source is
simulator draft 3 and the provider is **fake-chat**. The readiness condition is
deliberately declared synthetic input; this image demonstrates the final UI and
renderer, with a compact arrow and a separate green condition area.

The entire card, both participants, the arrow and the full condition are visible
at 1440 × 1000 px. Its 541 × 176 px SVG renders at 676.25 × 220 px, with 15 px
minimum labels. The page and visible SVG text contain no UUID or SHA. This is an
unmodified screenshot of the running product. The four earlier simulator images
are preserved as historical evidence.

## Genuine intersystem baseline · known direction error

**Known model error:** the request arrow starts at the accounting provider and
points to the application platform. Independent review identified the reversed
call direction. This recorded output remains a discussion sketch and has not
been accepted into the architecture draft.

- [Unchanged chat card](local-model/intersystem-v1-direction-error-card-1440-light.png).
- [Unchanged enlarged view](local-model/intersystem-v1-direction-error-detail-1440-light.png).

The genuine local 4B request was submitted through the normal UI with the pinned
parts I–II excerpt, two participants, one call and separate short citations.
The server saved the record with HTTP 201. Its entire 536 × 185 px SVG is visible
in the card at 670 × 231.25 px inside a 695 × 255 px canvas, with 15 px minimum
labels. At 200% in the detail view, the 1072 × 370 px image fits a 1314 × 394 px
canvas, with 24 px minimum labels. Neither view clips the diagram or exposes a
UUID or SHA in the visible page or SVG text. No image correction or raw model
export is included.

Earlier genuine readiness-edit attempts produced no child after timeout and
repeated port-field validation failures. A later normal request saved the real
linked variant 2 described below. Proposal acceptance above remains explicitly
labeled simulator coverage.

## Genuine readiness variant 2

The normal source-pinned edit returned HTTP 201 and saved variant 2 with the
original variant 1 as its parent. Source metadata, model digest, participant
identities and labels match the original. The green condition area adds the
requested readiness gate while retaining the documented schedule. Documented
port 443 is stored with the protocol after evidence-backed formatting
normalization; it is not stored as a security property.

- [Actual chat card](local-model/data-flow-readiness-v2-card-1440-light.png).
- [Actual enlarged view](local-model/data-flow-readiness-v2-detail-1440-light.png).
- [Stored V1/V2 comparison](local-model/data-flow-readiness-v2-comparison-pair-1440-light.png).

The entire card fits the 1440 × 1000 px viewport. Its 529 × 199 px SVG renders
at 661.25 × 248.75 px, with 15 px minimum labels and no clipping. At 200%, the
1058 × 398 px diagram fits the enlarged canvas with 24 px minimum labels. The
page and visible SVG text contain no UUID or SHA.

Both saved images load in comparison; pair/overlay switching, zoom panning and
keyboard movement of the boundary passed. The paired overview uses fit mode;
zoom controls and the individual views support closer reading. V1 retains its
earlier rendering style, so the visual comparison includes formatting changes.
All images are direct, unmodified screenshots of the running product.

## Identical role-query rerun after schema fix · semantic review failed

**Remaining semantic errors:** the hosting platform is an unsupported requester,
and the visible condition “до 06:00” contradicts R-02's 06:00 start and 06:15
finish. The arrow now reaches the documented API owner, but this output remains
an unaccepted discussion sketch.

- [Actual schema-fix rerun card](local-model/intersystem-role-clarified-schema-fix-v1-card-1440-light.png).
- [Actual schema-fix rerun detail](local-model/intersystem-role-clarified-schema-fix-v1-detail-1440-light.png).

The earlier role-clarified UI operation ended with HTTP 503 and no saved record.
After the generation schema constrained references to null for a pinned draft
with no registered architecture objects, the identical UI instruction saved a
fresh variant 1 with HTTP 201. Source metadata and model digest match the first
baseline, and the submitted instruction matches the unchanged query. No
participant or reference was edited manually. Independent review found valid
quotes, HTTPS/443 and null references, alongside the two semantic errors above.

The entire card and its 525 × 171 px SVG are visible. It renders at
656.25 × 213.75 px with 15 px minimum labels; the 200% detail view renders at
1050 × 342 px with 24 px labels. Neither view clips the diagram or exposes a
UUID or SHA in visible page or SVG text. Both images are unmodified screenshots
of the saved result. Raw records and provider traces remain private.
