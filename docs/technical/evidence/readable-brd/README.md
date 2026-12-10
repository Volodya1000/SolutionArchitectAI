# Readable BRD labels

Captured on 10 December 2026 from this branch's React/Vite UI against the
acceptance FastAPI service and PostgreSQL database. The uploaded Markdown contains
the canonical reporting example's R-02 and three relevant corporate facts from
parts I and II, excluding the expected design in part III. The configured live provider returned HTTP 503, so extraction used
the disclosed deterministic `fake-chat` adapter. These images verify presentation
and saved source navigation, not model quality.

The [desktop mockup in PR #40](https://github.com/Volodya1000/SolutionArchitectAI/pull/40) and
[example PDF](../../../pdf/example.pdf) informed the source codes and revision labels.

- [Requirements, desktop](requirements-desktop.png): saved R-02 source code, clean
  formulation, state, original source link and discussion action.
- [Analysis chooser, desktop](analysis-desktop.png): named source revision and
  dated analysis in place of UUID prefixes.
- [Requirements, phone](requirements-mobile.png): the same source code and
  requirement in the existing card layout at 390 pixels.
- [Document versions, desktop](documents-desktop.png) and
  [phone](documents-mobile.png): named revisions; source UUID/SHA are available
  through collapsed technical details. The opened v1 stays pinned after v2 exists.
- [Version history, desktop](versions-desktop.png) and
  [phone](versions-mobile.png): same filename, distinct v1 and v2 links.

Versions use v1/v2 from the complete, server-ordered revision list, which also
separates revisions uploaded with identical names and timestamps. Standalone
metadata falls back to the saved upload date while history loads or is unavailable.
Only verified evidence with an explicit code is displayed as a source ID. Older
records without one receive local candidate numbers, stable through filtering.
All API values and source/run/fragment URLs retain their original internal IDs.
Git operations continue to expose actual Git SHAs.

Checks: 73 focused Vitest tests, TypeScript, ESLint and a production build.
Four focused real-stack Playwright tests passed, including original source
navigation after another revision is uploaded and narrow dark-layout accessibility. A temporary
regression to UUID prefixes made all five original label tests fail; the change
was restored and the tests passed. Browser captures checked page overflow at
1440×1000 and 390×844 and recorded no uncaught page errors.
See [capture metadata](capture-data.json) for the saved analysis and version IDs.
