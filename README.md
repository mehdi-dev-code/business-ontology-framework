# Business Ontology Framework

A reusable, domain-agnostic framework that gives AI agents a structured understanding of a business domain. Define concepts, properties, synonyms, relationships, metrics and source mappings in YAML; load CSV data; build an in-memory knowledge graph; resolve natural-language terms; execute safe analytical metrics with DuckDB; and expose read-only capabilities through an MCP server.

## What is included

- **Ontology schema and validation** using Pydantic and YAML.
- **CSV adapter** with checks for missing files, columns, keys and basic data types.
- **In-memory graph** with nodes, directed relationships and traversal.
- **Semantic layer** for exact/synonym/fuzzy term resolution, relationship pathfinding and answerability checks.
- **Metric engine** using DuckDB and parameterized filters. It does not accept arbitrary SQL from users.
- **MCP server** with read-only tools for agent clients.
- **CLI**, sample retail data, and retail / healthcare / education ontology templates.
- **Automated tests**.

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

From the project root:

```powershell
python -m ontology_framework.cli validate --ontology templates/retail/ontology.yaml
python -m ontology_framework.cli demo --ontology templates/retail/ontology.yaml --data examples/retail
```

Run tests:
```powershell
python -m pytest -v
```

Start the MCP server manually (for an MCP host that launches/connects to it):
```powershell
python -m ontology_framework.mcp_server
```

The MCP server uses stdio transport by default. To verify the server locally, stop any manually running server and run this test client from a second terminal (with the project virtual environment activated):
```powershell
python test_mcp_client.py
```

The test client launches its own server subprocess, discovers the registered tools, and smoke-tests them against the included synthetic retail data. It does not connect to a separately running stdio server.

## Example agent questions

- "What is the total revenue?"
- "What is revenue for orders above 3,000?"
- "How are customers connected to orders?"
- "Can this ontology answer a question about customer region?"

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
 In-memory Graph        Metric Engine
        ^                 (DuckDB)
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
- Fuzzy matching is a convenience, not proof of semantic equivalence. Review ambiguous matches.
- The sample datasets are synthetic and only demonstrate the framework.
- Healthcare and education files are starter ontology templates, not validated real-world clinical or institutional schemas.
- DuckDB performs analytical queries over loaded data; it is not the graph database.
- Metric filters currently apply to properties on the metric's own concept. Cross-concept filters (for example, filtering Order revenue by Customer region) are not implemented yet.
- For production use, add authentication/authorization, audit logging, data governance, stronger type validation, deployment monitoring and domain expert review.

## Project layout

```text
ontology_framework/
  ontology/       # Pydantic schema, YAML loader, validator
  adapters/       # CSV loading and validation
  graph/          # Graph store and graph builder
  semantic/       # Term resolution, paths, answerability
  metrics/        # Safe DuckDB metric execution
  mcp_server/     # MCP tools
  cli.py
templates/
  retail/
  healthcare/
  education/
examples/retail/
tests/
docs/
```

## Add a new domain

1. Create a folder under `templates/`.
2. Write an `ontology.yaml` using the retail template as a guide.
3. Add CSV files matching each concept mapping.
4. Run `validate` to check the ontology and source files.
5. Use `demo` to build the graph and execute a sample metric.
6. Add domain-specific tests before connecting an agent.

## License

MIT. See `LICENSE`.
