"""Smoke-test the Business Ontology Framework MCP server over stdio.

Run from the project root with the project's virtual environment activated:
    python test_mcp_client.py

The client launches its own MCP server subprocess. Stop any separately running
server first; this script does not connect to an already-running stdio process.
"""

import asyncio
import os
import sys

from fastmcp import Client
from fastmcp.client.transports import StdioTransport


async def main() -> None:
    project_dir = os.path.dirname(os.path.abspath(__file__))
    transport = StdioTransport(
        command=sys.executable,
        args=["-m", "ontology_framework.mcp_server"],
        cwd=project_dir,
    )

    print("Connecting to Business Ontology Framework MCP server...")

    async with Client(transport) as client:
        print("Connected successfully.\n")

        tools = await client.list_tools()
        print(f"Discovered {len(tools)} MCP tools:")
        for tool in tools:
            print(f"- {tool.name}: {tool.description}")

        # Smoke-test every registered tool against the included retail demo data.
        calls = [
            ("get_ontology_overview", {}),
            ("list_concepts", {}),
            ("search_concepts", {"term": "Customer"}),
            ("get_concept", {"concept_name": "Customer"}),
            ("get_relationships", {"concept_name": "Customer"}),
            ("find_path", {"start_concept": "Customer", "end_concept": "Order"}),
            ("get_metric", {"metric_name": "Revenue"}),
            ("check_answerable", {"concepts_json": '["Customer", "Order"]', "metric": "Revenue"}),
            ("query_graph", {"concept_name": "Customer", "node_id": "C001", "direction": "out"}),
        ]

        available = {tool.name for tool in tools}
        print("\nRunning tool smoke tests:")
        passed = 0
        failed = 0

        for name, arguments in calls:
            if name not in available:
                print(f"[FAIL] {name}: tool was not registered")
                failed += 1
                continue
            try:
                result = await client.call_tool(name, arguments)
                if getattr(result, "isError", False):
                    print(f"[FAIL] {name}: {result}")
                    failed += 1
                else:
                    print(f"[PASS] {name}: {result}")
                    passed += 1
            except Exception as exc:
                print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
                failed += 1

        print(f"\nSmoke-test summary: {passed} passed, {failed} failed.")
        if failed:
            raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
