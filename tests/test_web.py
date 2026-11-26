"""Browser interface: the JSON API, its input checks and its localhost guard (no browser needed)."""
import http.client
import json
import threading

import pytest

from ontology_framework.web.server import App, create_server, load_domains


@pytest.fixture(scope="module")
def port():
    app = App(load_domains(), default="retail")
    server = create_server(app, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def request(port, method, path, body=None, headers=None, raw=None):
    headers = dict(headers or {})
    payload = raw
    if body is not None:
        payload = json.dumps(body)
        headers.setdefault("Content-Type", "application/json")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request(method, path, body=payload, headers=headers)
    response = conn.getresponse()
    data = response.read()
    content_type = response.getheader("Content-Type", "")
    conn.close()
    return response.status, (json.loads(data) if "json" in content_type else data.decode("utf-8"))


def call(port, tool, args=None, domain="retail"):
    status, body = request(port, "POST", "/api/call", {"domain": domain, "tool": tool, "args": args or {}})
    assert status == 200, body
    return body["result"]


def test_index_page_is_one_self_contained_file(port):
    status, html = request(port, "GET", "/")
    assert status == 200
    assert "Business Ontology Framework" in html
    assert 'src="http' not in html and 'href="http' not in html   # nothing loaded from the internet


def test_domains_and_state(port):
    status, info = request(port, "GET", "/api/domains")
    assert status == 200 and info["default"] == "retail"
    assert {d["id"] for d in info["domains"]} == {"retail", "healthcare", "education"}
    status, state = request(port, "GET", "/api/state?domain=retail")
    assert status == 200
    assert "Customer" in [c["name"] for c in state["ontology"]["concepts"]]
    assert "Revenue" in [m["name"] for m in state["metrics"]]
    assert "ontology:" in state["yaml"]


def test_metric_filtered_through_a_related_concept(port):
    result = call(port, "get_metric", {"metric_name": "Revenue",
                                       "filters": [{"property": "Customer.region", "operator": "=", "value": "Punjab"}]})
    assert result["value"] == 11700
    assert result["plan"]["explanation"]


def test_metric_grouped_by_related_property(port):
    result = call(port, "get_metric", {"metric_name": "Revenue", "group_by": ["Customer.region"]})
    assert {g["Customer.region"]: g["value"] for g in result["groups"]} == {"Punjab": 11700, "Sindh": 3500}


def test_filters_through_a_shared_concept_use_the_same_row(port):
    result = call(port, "get_metric", {"metric_name": "StudentCount", "filters": [
        {"property": "Enrollment.grade", "operator": "=", "value": "A"},
        {"property": "Course.title", "operator": "=", "value": "Databases"}]}, domain="education")
    assert result["value"] == 1


def test_explain_only_returns_a_plan_without_a_value(port):
    result = call(port, "get_metric", {"metric_name": "Revenue", "group_by": ["Customer.region"], "explain_only": True})
    assert "value" not in result and "groups" not in result and result["plan"]["explanation"]


def test_search_check_and_path(port):
    assert call(port, "search_concepts", {"term": "client"})["canonical"] == "Customer"
    assert call(port, "check_answerable", {"terms": ["advertising spend"]})["status"] == "NOT_ANSWERABLE"
    assert call(port, "find_path", {"start_concept": "Customer", "end_concept": "Order"})["found"] is True


def test_graph_neighbours_and_data_rows(port):
    related = call(port, "query_graph", {"concept_name": "Customer", "node_id": "C001", "direction": "out"})
    assert {n["id"] for n in related} == {"O001", "O002"}
    status, rows = request(port, "GET", "/api/data?domain=retail&concept=Customer")
    assert status == 200 and rows["key"] == "id" and rows["total"] == 3 and len(rows["rows"]) == 3


def test_expected_problems_come_back_as_error_results(port):
    result = call(port, "get_metric", {"metric_name": "NoSuchMetric"})
    assert "error" in result


def test_only_known_tools_run_and_arguments_are_checked(port):
    status, body = request(port, "POST", "/api/call", {"tool": "execute_sql", "args": {"sql": "select 1"}})
    assert status == 404 and "Unknown tool" in body["error"]
    status, body = request(port, "POST", "/api/call", {"tool": "search_concepts", "args": {"term": 5}})
    assert status == 400
    status, body = request(port, "POST", "/api/call", {"tool": "get_metric", "args": {"metric_name": "Revenue", "filters": "x"}})
    assert status == 400


def test_request_hardening(port):
    status, _ = request(port, "POST", "/api/call", raw='{"tool": "list_concepts"}', headers={"Content-Type": "text/plain"})
    assert status == 415
    status, _ = request(port, "POST", "/api/call", raw="{not json", headers={"Content-Type": "application/json"})
    assert status == 400
    status, _ = request(port, "GET", "/api/domains", headers={"Host": "evil.example"})
    assert status == 403
    status, _ = request(port, "GET", "/api/state?domain=nope")
    assert status == 404
    status, _ = request(port, "GET", "/api/data?domain=retail&concept=Nope")
    assert status == 404
