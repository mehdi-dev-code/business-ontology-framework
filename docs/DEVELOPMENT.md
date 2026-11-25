# Development notes

## Core contracts

- Ontology files describe domain concepts and relationships, not application-specific agent prompts.
- The CSV adapter returns one pandas DataFrame per mapped concept; `frames_to_records` turns them into plain, JSON-safe records.
- Graph node identity is `(concept_name, key_value)`. Relationship direction follows YAML `from` -> `to`.
- `OntologyService` (service.py) is the single place where tool behaviour lives. The MCP server only registers it, so new front ends (REST, CLI, notebooks) reuse it.
- Metric definitions are allowlisted: only declared metrics, properties of the metric's concept and a fixed operator set reach SQL; every value is a bound parameter and is checked against the property type.
- MCP tools are read-only.
- `query/planner.py` is pure reasoning (no data, no SQL); `MetricEngine` only compiles its `QueryPlan` into one parameterized statement. See `docs/QUERY_PLANNER.md`.

## Extending the framework

Implement new adapters that return the same `{concept_name: DataFrame}` structure. For persistent graph storage, implement `GraphStore`. Keep metric execution parameterized and restrict all identifiers/operators to ontology allowlists.

## Known limitations

- The graph is in memory; joins are index based (linear in rows) and suited to small and medium datasets.
- The planner supports one metric concept per query, `AND` conditions, and group-by along to-one paths. Metrics spanning several concepts, `OR`, and `HAVING` are not supported.
- Fuzzy resolution may return a near match. Applications should show `match`/`score` and ask for clarification when a result is `ambiguous`.
- Cardinality is checked as data-quality warnings, not enforced.

## Testing

`python -m pytest -v` runs the unit tests. `python test_mcp_client.py` starts the real MCP server over stdio and checks every tool.
