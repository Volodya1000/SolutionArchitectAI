# Reporting draft runtime fixture

Derived from the [manual reporting reference](../../../../docs/examples/reporting-system/expected-result.md).
This is synthetic domain data, not an LLM result or an approved architecture.

The snapshot preserves all 31 object IDs, 26 relationship IDs, source IDs/version hashes,
six decisions, folders, view IDs, nodes, edges, groups, provenance and reference properties.
Russian documentary fields are mapped to typed Domain responsibilities. Initial explicit
coordinates differ by view because the documentary reference specifies automatic layout.
Runtime format `1.0` is independent of documentary format `1.1`.

Unit tests cover Domain commands, invariants and canonical serialization; PostgreSQL/API
tests use the same fixture for saved revisions and repair. See the
[manual API sequence](../../../../docs/technical/architecture-drafts.md).
