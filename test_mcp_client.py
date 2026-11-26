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
        # (tool, arguments, text that must appear in the result)
        calls = [
            ("get_ontology_overview", {}, "retail"),
            ("list_concepts", {}, "Customer"),
            ("list_metrics", {}, "filterable_properties"),
            ("search_concepts", {"term": "buyer"}, "Customer"),
            ("get_concept", {"concept_name": "Customer"}, "region"),
            ("get_relationships", {"concept_name": "buyer"}, "PLACED"),
            ("find_path", {"start_concept": "buyer", "end_concept": "purchase"}, "Order"),
            ("get_metric", {"metric_name": "Revenue"}, "15200"),
            ("get_metric", {"metric_name": "sales",
                            "filters_json": '[{"property": "total", "operator": ">", "value": 3000}]'}, "12700"),
            ("get_metric", {"metric_name": "Revenue",
                            "filters_json": '[{"property": "Customer.region", "operator": "=", "value": "Punjab"}]'},
             "11700"),
            ("get_metric", {"metric_name": "sales", "group_by": ["Customer.region"]}, "Sindh"),
            ("get_metric", {"metric_name": "Revenue",
                            "filters_json": '[{"property": "Product.name", "operator": "=", "value": "Laptop"}]'},
             "No relationship path"),
            # v1.3.2: group_by as JSON text, `in`, a related count metric, explain_only, clean errors
            ("get_metric", {"metric_name": "sales", "group_by": '["Customer.region"]'}, "Sindh"),
            ("get_metric", {"metric_name": "Revenue", "filters_json":
                            '[{"property": "Customer.region", "operator": "in", "value": ["Punjab", "Sindh"]}]'}, "15200"),
            ("get_metric", {"metric_name": "CustomerCount", "filters_json":
                            '[{"property": "Order.total", "operator": ">", "value": 2000}]'}, '"value":3}'),
            ("get_metric", {"metric_name": "Revenue", "explain_only": True, "filters_json":
                            '[{"property": "buyer.region", "operator": "=", "value": "Punjab"}]'}, "PLACED"),
            ("get_metric", {"metric_name": "Revenue", "filters_json":
                            '[{"property": "Customer.region", "operator": "=", "value": ["Punjab"]}]'}, "use operator 'in'"),
            ("check_answerable", {"concepts_json": '["Customer", "region"]', "metric": "Revenue"}, "can_group_by"),
            ("check_answerable", {"concepts_json": '["Spaceship"]'}, "NOT_ANSWERABLE"),
            ("query_graph", {"concept_name": "Customer", "node_id": "C001", "direction": "out"}, "O001"),
        ]

        available = {tool.name for tool in tools}
        print("\nRunning tool smoke tests:")
        passed = 0
        failed = 0

        for name, arguments, expected in calls:
            if name not in available:
                print(f"[FAIL] {name}: tool was not registered")
                failed += 1
                continue
            try:
                result = await client.call_tool(name, arguments)
                if getattr(result, "isError", False):
                    print(f"[FAIL] {name}: {result}")
                    failed += 1
                elif expected not in str(result):
                    print(f"[FAIL] {name}: expected {expected!r} in {result}")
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
