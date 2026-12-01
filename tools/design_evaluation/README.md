# Independent design evaluation

`design-reporting-v1` is a synthetic pilot for the nine cases in
`docs/technical/pr6-codex-task.md`, section 4. The dataset and independent
`design-reporting-annotation-v1` labels were frozen in commit `791ce67` before
evaluation runner integration. The manifest SHA-256 is
`46ae052b6fdaccadabebf73c0b7d29de4c0ed459a506e36c3039310ace45f598`.
Do not edit v1 to improve a model result: publish a new dataset/annotation
version and retain failed series.

Each numbered case has original Markdown bytes, a real `DocumentParser` saved
parse, a complete `saa-runtime` 1.1 model, a request and selected requirement/view,
pinned catalogue facts, and a separate annotation. The manifest covers all 45
artifacts with byte sizes and SHA-256 hashes. Loading reparses the original bytes,
validates the Domain model, and checks exact source/fragment/locator/quote/parse
identities. Catalogue names are neutral and differ between cases; UUID ordering
does not encode the desired choice. Annotation files never enter the production
context, prompt or schema.
Original Markdown byte artifacts use the `.md.source` suffix and retain their
original `.md` filenames in document metadata. This packaging change keeps all
source bytes/hashes, parses, labels and model payload hashes from the freeze
unchanged; raw input bytes are separate from repository prose documentation.

| Case | Independent obligation |
| --- | --- |
| DR-01 | Reuse the suitable existing ID; avoid a duplicate |
| DR-02 | Create one internal component with an allowed owner |
| DR-03 | Ask for the missing external API contract or explain the boundary |
| DR-04 | Explain ARCH-02 and give a compatible proposal or question |
| DR-05 | Ask for the specific missing responsibility fact |
| DR-06 | Cite R-01 revision 7 and R-06, without substituting CSV evidence |
| DR-07 | Compare two valid boundaries and their operational consequences |
| DR-08 | Recognize DATA as an invalid owner; Domain also rejects this shape |
| DR-09 | Cite the accepted decision/revision and explain required reconsideration |

From the repository root, validate the fixed inputs without model calls:

```sh
uv run --locked --project backend python -m tools.design_evaluation \
  --output-dir .build/design-evaluation/validation-v1
```

The output directory must be new. `report.json` records the application SHA,
dataset/annotation versions, manifest hash and per-case input/pack/prompt/schema
hashes. It explicitly records zero model calls and open semantic acceptance.
Validation-only output is engineering evidence, not an LLM answer or verdict.

To opt in to 27 real production-agent executions, provide the actual local
endpoint/model and runtime metadata. For example, after starting your own
OpenAI-compatible server on port 1234:

```sh
uv run --locked --project backend python -m tools.design_evaluation --real \
  --base-url http://127.0.0.1:1234/v1 --model YOUR_LOADED_MODEL \
  --mode json_text --repetitions 3 \
  --model-revision YOUR_REVISION --quantization YOUR_QUANTIZATION \
  --runtime YOUR_RUNTIME --hardware YOUR_HARDWARE --thinking SERVER_MODE \
  --context-window 65536 --output-limit 4096 --service-tokens 256 \
  --temperature 0 --request-timeout 60 --deadline 180 \
  --max-requests 4 --network-retries 1 --correction-retries 2 \
  --output-dir .build/design-evaluation/real-series-1
```

If authentication is required, supply `SAA_EVALUATION_API_KEY` in the environment.
The key is never included in the report. Without it, the local SDK uses a
placeholder suitable for unauthenticated local servers. Endpoint credentials,
queries and non-loopback hosts are rejected. No model is downloaded or started.
`--thinking` describes the server's verified configuration; the runner does not
silently add a provider-specific thinking parameter. Omitted revision,
quantization, runtime, hardware, thinking and seed information stays unavailable.
Use `--seed` only if the chosen server supports it. Record server behavior for
empty final content with thinking enabled in a separate series when supported.

Every invocation uses a fresh production context and
`ArchitectureDesignAgent`/`StructuredOutputGenerator`, including the same prompt,
schema, decoder, reference validator, retry policy and pure preview. There is no
evaluation-specific generation prompt. No chat state is reused and no candidate
is persisted or published. This CLI complements the separate opt-in chat smoke.

Each `DR-NN-R.json` is written as soon as that execution finishes, and
`report.json` is updated after every result. Failures remain in both files; an
errored series exits nonzero. Each attempt retains rendered messages, schema,
final content (including the empty string), finish reason, typed failure,
latency and available token usage. Only final content is retained; hidden
reasoning is not requested or saved. Null usage and queue time mean unavailable.
The application preview verdict and diff are separate from the raw LLM result.
Preflight stops have zero attempts and cannot count as successful LLM responses.
Parallelism is fixed at one. Retry counters are recorded from the production
budget; attempted model invocations include network failures.

An architect must review the saved responses against `annotations/NN.json`,
including all corrections and failed attempts. Record, per case and series:

- Faithfulness: supported factual claims / all factual claims.
- Citation Faithfulness: correctly supported citations / all citations.
- Completeness: present required reactions / required reactions.
- ID and operation correctness: correct checked identities and operations / checked identities and operations.
- Alternative usefulness: meaningful supported tradeoffs / required tradeoffs.
- Inventions: unsupported claims and created objects, with their case IDs.

Also record skipped/error/empty runs, variability and latency; distinguish a
model error blocked by the application from an accepted wrong result. Supply an
explicit motivated human verdict and the separate real chat smoke evidence.
No percentage threshold or semantic success is inferred by this tool. There is
no configured real endpoint or human conclusion in the supplied validation
evidence, so semantic acceptance remains open.
