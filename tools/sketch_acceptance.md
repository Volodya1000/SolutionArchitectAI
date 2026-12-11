# Live editable sketch acceptance

This opt-in path uses the real application document parser, requirements analysis,
analysis import and sketch APIs. It does not install an expected architecture,
synthetic catalogue or fixture response. Run it against a separate, initialized,
empty task. Generation uses the model configured by that application; the tool
does not configure, start or download a model and never reads an API key.

The source is the actual `docs/pdf/example.pdf`. Preparation copies physical
pages 2–5, containing Parts I and II, into a separate PDF and records hashes. It
excludes the contents page and Part III. A guard rejects changed page boundaries.
The original PDF must never be uploaded for this acceptance run. Read Part III
only when independently assessing the resulting candidate; it is one possible
solution, so supported alternatives should be judged on their requirements.

From the repository root, with the locked backend environment installed:

```sh
backend/.venv/bin/python -m tools.sketch_acceptance prepare \
  --output-dir .build/sketch-acceptance/series-1
backend/.venv/bin/python -m tools.sketch_acceptance analyze \
  --api http://127.0.0.1:3911 \
  --output-dir .build/sketch-acceptance/series-1
backend/.venv/bin/python -m tools.sketch_acceptance generate \
  --api http://127.0.0.1:3911 --kind data_flow \
  --output-dir .build/sketch-acceptance/series-1
backend/.venv/bin/python -m tools.sketch_acceptance generate \
  --api http://127.0.0.1:3911 --kind intersystem \
  --output-dir .build/sketch-acceptance/series-1
backend/.venv/bin/python -m tools.sketch_acceptance generate \
  --api http://127.0.0.1:3911 --kind data_flow --revise \
  --output-dir .build/sketch-acceptance/series-1
```

`--task-id` selects another initialized task. The default is the development
task ending in `0002`. The client rejects non-loopback origins and disables
environment HTTP proxies for local application calls. No architecture is
published or accepted by these commands.

Every request and response is retained, including HTTP failures. Failed analysis
is never imported. A stopped client can continue polling the same run with
`resume-analysis --run-id UUID`. To retry a failed model run, prepare a new output
directory and pass `analyze --upload-record PREVIOUS/upload.json`: the tool checks
the server version's digest against the isolated PDF before reuse. Keep previous
failed series. No hidden model retry or semantic pass is inferred by this tool.

Assess the saved graph, source citations, PlantUML and SVG independently:

- Data flows show where payloads go; intersystem edges show who initiates the
  call. Check representative cases where those directions differ.
- Conditions include access checks, delivery protection, loading/recovery and
  reference-data readiness. Do not count a cited paragraph as proof that its
  condition actually appears in the diagram.
- The revision has the original as its parent, preserves supported flows and
  makes the requested reference-data behavior explicit.
- Citations support the actual claims; introduced responsibilities and choices
  have a source or are explicitly identified as assumptions.
- Rendered SVG labels, arrow direction, legend and conditions remain readable.
  Record unsupported or omitted behavior without converting structural validity
  into semantic acceptance.

Browser submission, reload/history comparison, desktop/mobile rendering and
screenshots are separate acceptance evidence. API artifacts alone do not prove
those UI behaviors.
