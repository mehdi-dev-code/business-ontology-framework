# Changelog

## 1.2.0
### Fixed
- `check_answerable` now accepts properties (`region`, `Customer.region`), relationships and metrics, and requires the metric's concept to be connected to the others. The README example question returns ANSWERABLE.
- Shared property names (`id`, `name`) are reported as `ambiguous` with candidates instead of silently resolving to the last concept defined.
- `find_path`, `get_concept`, `get_relationships` and `query_graph` resolve synonyms like the other tools.
- Validation errors print real line breaks (they showed a literal `\n`).
- Graph builder: empty/NaN join values no longer match each other; joins use an index instead of nested loops; broken references and cardinality violations are reported (`--strict` to fail).
- CSV identifiers keep leading zeros; missing values and dates are JSON-safe in tool output.
- `PathFinder.find_path(a, a)` returns the same structure as other paths.
- A property can no longer overwrite a node's `concept`.
### Added
- `OntologyService`, `list_metrics` tool, configurable MCP server (`--ontology`, `--data`, env vars).
- CLI `--domain`, `--metric`, `--filter`, `--strict`; healthcare and education example data.
- Typed metric filter values (numbers, dates) with clear errors.
- Validator: shared-term check, metric property check, reserved name.
- Tests for adapters, graph integrity, resolver, answerability, metrics, service, CLI and all three templates.
- `CONTRIBUTING.md` (Git Flow), `requirements-dev.txt`.
### Changed
- Version numbers aligned (1.2.0); `pytest` moved out of runtime requirements.

## 1.1.0
- Baseline imported from the first delivered version.
