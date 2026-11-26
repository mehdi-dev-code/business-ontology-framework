# Business Ontology Framework

A reusable, domain-agnostic framework that gives AI agents a structured understanding of a business domain. Define concepts, properties, synonyms, relationships, metrics and source mappings in YAML; load CSV data; build an in-memory knowledge graph; resolve natural-language terms; execute safe analytical metrics with DuckDB; and expose read-only capabilities through an MCP server.

## What is included

- **Ontology schema and validation** using Pydantic and YAML.
- **CSV adapter** with checks for missing files, columns, keys and basic data types.
- **In-memory graph** with nodes, directed relationships and traversal.
- **Semantic layer** for exact/synonym/fuzzy term resolution, relationship pathfinding and answerability checks.
- **Query planner and metric engine** (DuckDB). Metrics can be filtered and grouped by properties of *related* concepts: the planner discovers the join path from the declared relationships, nothing is hard-coded. Parameterized values only; no arbitrary SQL from users.
- **MCP server** with read-only tools for agent clients (any domain via `--ontology/--data`).
- **CLI**, sample retail data, and retail / healthcare / education ontology templates.
- **Automated tests** and a version history in `CHANGELOG.md`; branching rules in `CONTRIBUTING.md`.

## Requirements

- Windows 10/11, macOS or Linux
- Python 3.10 or newer (Python 3.11/3.12 recommended)
- 8 GB RAM recommended
- No GPU required
- Approximately 1–2 GB free disk space recommended for Python and dependencies. Actual use depends on your Python environment.

## Windows setup

Open PowerShell in the extracted project folder:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation, run this once in that terminal:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

## Run the demo

From the project root (the virtual environment must be active):

```powershell
python -m ontology_framework.cli validate --domain retail
python -m ontology_framework.cli demo --domain retail
python -m ontology_framework.cli demo --domain education
python -m ontology_framework.cli demo --domain retail --metric Revenue --filter "total>3000"
python -m ontology_framework.cli demo --domain retail --metric Revenue --filter "Customer.region=Punjab"
python -m ontology_framework.cli demo --domain retail --metric Revenue --group-by Customer.region
python -m ontology_framework.cli demo --domain education --metric EnrollmentCount --group-by Student.program --group-by Course.title
```

`--domain` uses the bundled template and example data (retail, healthcare, education). For your own
files use `--ontology path\to\ontology.yaml --data path\to\csv_folder`. Add `--strict` to `demo` to fail when
the data has broken references (for example an order whose `customer_id` matches no customer); without it
they are printed as warnings.

Run the tests (the tests need `pip install -r requirements-dev.txt`):
```powershell
python -m pytest -v
```

Start the MCP server (stdio) for an MCP host such as Claude Desktop:
```powershell
python -m ontology_framework.mcp_server                       # retail example
python -m ontology_framework.mcp_server --ontology templates/education/ontology.yaml --data examples/education
```
The same can be set with the `ONTOLOGY_PATH` and `ONTOLOGY_DATA_DIR` environment variables.

To verify the server end to end, run the smoke client (it starts its own server process and checks every tool's result):
```powershell
python test_mcp_client.py
```

## Browser interface

The framework can be explored in a browser, not only in a terminal. Nothing extra needs installing.

```powershell
python -m ontology_framework.web --open
```

This serves a local page at http://127.0.0.1:8000 with the retail, healthcare and education domains. Options:

| Option | Meaning |
| --- | --- |
| `--domain education` | Domain shown first |
| `--ontology path\to\ontology.yaml --data path\to\csv_folder` | Serve your own ontology instead of the bundled domains |
| `--port 8010` | Use another port if 8000 is busy |
| `--strict` | Refuse to start if the data has broken references |
| `--open` | Open the page in your default browser |

What the page shows:

- **Ontology map:** concepts as cards and relationships as arrows, drawn from the YAML. Select a card to read its properties, synonyms, relationships, metrics and data file. The YAML itself is one click away.
- **Ask a question:** choose a metric, add filters on related concepts and split it into groups. The page shows the answer, the join path that produced it, and the exact MCP call an agent would send.
- **Terms and paths:** look up a business word ("client", "territory"), see how ambiguity is reported, and find the declared path between two concepts.
- **Can it be answered?:** `check_answerable` with a clear status (answerable, not answerable, ambiguous).
- **Browse the data:** the CSV rows behind each concept and the records linked to any row in the knowledge graph.
- **Agent calls:** the ten read-only tools and a log of every call made in the session.

The page calls the same `OntologyService` methods as the MCP server, so what you see is what an agent gets. It is read-only. The server only runs the ten known tools, checks every argument, accepts JSON only, and listens on localhost with a `Host` header check. It has no login, so do not expose it with `--host 0.0.0.0` on an untrusted network.

## MCP tools

| Tool | Purpose |
| --- | --- |
| `get_ontology_overview` | Names of concepts, relationships, metrics; graph size; data warnings |
| `list_concepts`, `get_concept` | Concept definitions (synonyms accepted) |
| `list_metrics` | Executable metrics, the properties of their own concept, and the properties of *related* concepts (with join path and `can_group_by`) that can filter or group them |
| `search_concepts` | Resolve a business term; reports `ambiguous` with candidates instead of guessing |
| `get_relationships`, `find_path` | Declared relationships and the shortest path between concepts (synonyms accepted) |
| `get_metric` | Run a declared metric with typed filters and `group_by`, across related concepts. Operators: `= != > >= < <= contains in`. Filters that go through the same related concept must hold for the same row of it. The result includes a `plan` explaining the joins; `explain_only` returns just the plan |
| `check_answerable` | Is a question covered and connected, and can `get_metric` execute it (`executable_by_metric_engine`, `query_paths`)? Pass individual terms, not a whole sentence |
| `query_graph` | Nodes directly related to one node |

Expected problems (unknown term, bad filter, unknown node) come back as `{"error": ...}` objects so an agent can recover; invalid JSON arguments raise an error.

## Example agent questions

- "What is the total revenue?"
- "What is revenue for orders above 3,000?"
- "What is the total revenue generated by customers in Punjab?" (`get_metric` with `Customer.region = Punjab`: **11,700**, via `Order <-[PLACED]- Customer`)
- "Revenue by customer region" (`get_metric` with `group_by: ["Customer.region"]`: Punjab 11,700, Sindh 3,500)
- "How are customers connected to orders?"
- "Can this ontology answer a question about customer region?" (`check_answerable` with `["Customer", "region"]` and metric `Revenue`: ANSWERABLE and executable; `query_paths` shows the join path)

## Architecture

```text
AI Agent / MCP Client
        |
        v
    MCP Server
        |
        v
 Semantic Layer
 (term resolution, pathfinding, answerability)
        |
        +--------------------+
        |                    |
        v                    v
 In-memory Graph        Query Planner -> Metric Engine
        ^                 (join paths)     (DuckDB)
        |                    ^
        +---------+----------+
                  |
             CSV Adapter
                  ^
                  |
        YAML Ontology Definition
```

## Important scope and limitations

- The included graph store is in-memory; data is rebuilt when the process starts.
- CSV is the implemented source adapter. Database and API adapters are extension points, not included integrations.
- The MCP server is a local read-only tool server. It does not autonomously make business decisions or write to source systems.
- Fuzzy matching is a convenience, not proof of semantic equivalence. Terms that match several definitions (for example `id`, which every concept has) are returned as `ambiguous`; the client should ask the user.
- Relationship cardinality is checked when the graph is built and reported as warnings (or errors with `--strict`); it is not enforced as a database constraint.
- Cross-concept queries use the shortest path over declared relationships. If two equally short paths exist (for example billing and shipping customer) the planner refuses to guess and asks for `via`. Grouping is only allowed along to-one paths (each row belongs to exactly one group), otherwise totals would be overstated; filtering works along any path and counts each row once. Cardinality is taken from the ontology; if the data contradicts it, grouped queries fail loudly instead of returning wrong numbers.
- Not yet supported: metrics defined across several concepts, `OR` conditions, `HAVING`, and fuzzy matching of filter properties (execution uses exact names and synonyms only).
- The sample datasets are synthetic and only demonstrate the framework. Healthcare and education are starter templates, not validated clinical or institutional schemas.
- For production use, add authentication/authorization, audit logging, data governance, stronger type validation, deployment monitoring and domain expert review.

## Design references

The course brief points to ModernRelay/omnigraph and NVIDIA/auto-ontology as examples of the ontology-to-knowledge-graph idea. This project is an independent, deliberately small implementation of that idea in Python; it does not copy or depend on their code.

## Project layout

```text
ontology_framework/
  ontology/       # Pydantic schema, YAML loader, validator
  adapters/       # CSV loading and validation
  graph/          # Graph store and graph builder
  semantic/       # Term resolution, paths, answerability
  query/          # Relationship-aware query planner (join paths, fan-out safety, validation)
  metrics/        # Safe DuckDB metric execution from query plans
  service.py      # all tool logic (no MCP dependency)
  mcp_server/     # MCP tool registration
  web/            # Browser interface (stdlib server and one static page)
  cli.py
templates/
  retail/
  healthcare/
  education/
examples/         # retail, healthcare, education sample CSVs
tests/
docs/
```

## Add a new domain

1. Create a folder under `templates/`.
2. Write an `ontology.yaml` using the retail template as a guide.
3. Add CSV files matching each concept mapping.
4. Run `validate` to check the ontology and source files.
5. Use `demo --ontology ... --data ...` to build the graph and run every metric; fix any warnings it prints.
6. Add domain-specific tests before connecting an agent.

## License

MIT. See `LICENSE`.
