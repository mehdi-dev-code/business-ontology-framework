"""Browser interface: explore an ontology, ask metric questions and see how an agent would call the tools.

Run it with ``python -m ontology_framework.web`` and open http://127.0.0.1:8000.

Design notes
- Standard library only (``http.server``); the page is one static HTML file with no external resources.
- It calls the same ``OntologyService`` methods that the MCP server exposes, so what you see in the browser is
  what an agent gets. Nothing here writes data.
- Only a fixed list of tool names is callable, every argument is type-checked, and by default the server
  listens on localhost only and refuses requests whose ``Host`` header is not a localhost name.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import threading
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import __version__
from ..adapters.csv_adapter import frames_to_records
from ..service import OntologyService

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = Path(__file__).resolve().parent / "static"
BUILTIN_DOMAINS = ("retail", "healthcare", "education")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
MAX_BODY_BYTES = 1_000_000
MAX_ROWS = 500


@dataclass
class Domain:
    id: str
    label: str
    service: OntologyService
    yaml_path: Path | None = None


class RequestError(Exception):
    """A request the server refuses; carries the HTTP status to send."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------------------- tool whitelist
def _text(args: dict, name: str, required: bool = True) -> str | None:
    value = args.get(name)
    if value in (None, ""):
        if required:
            raise RequestError(f"Argument '{name}' is required.")
        return None
    if not isinstance(value, str):
        raise RequestError(f"Argument '{name}' must be text.")
    return value


def _list(args: dict, name: str, required: bool = False) -> list | None:
    value = args.get(name)
    if value is None:
        if required:
            raise RequestError(f"Argument '{name}' is required.")
        return None
    if not isinstance(value, list):
        raise RequestError(f"Argument '{name}' must be a list.")
    return value


TOOLS = {
    "get_ontology_overview": lambda s, a: s.overview(),
    "list_concepts": lambda s, a: s.list_concepts(),
    "list_metrics": lambda s, a: s.list_metrics(),
    "search_concepts": lambda s, a: s.search_concepts(_text(a, "term")),
    "get_concept": lambda s, a: s.get_concept(_text(a, "concept_name")),
    "get_relationships": lambda s, a: s.get_relationships(_text(a, "concept_name", required=False)),
    "find_path": lambda s, a: s.find_path(_text(a, "start_concept"), _text(a, "end_concept")),
    "get_metric": lambda s, a: s.get_metric(
        _text(a, "metric_name"), _list(a, "filters") or [], _list(a, "group_by"), bool(a.get("explain_only"))),
    "check_answerable": lambda s, a: s.check_answerable(
        [str(t) for t in _list(a, "terms", required=True)], _text(a, "metric", required=False)),
    "query_graph": lambda s, a: s.query_graph(
        _text(a, "concept_name"), _text(a, "node_id"),
        _text(a, "direction", required=False) or "out", _text(a, "relationship", required=False)),
}


def clean(value):
    """JSON-safe copy: NaN/inf become null (browsers cannot parse them) and unknown types become text."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [clean(v) for v in value]
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)


# ---------------------------------------------------------------------------- domains
def load_domains(ontology: str | None = None, data: str | None = None, strict: bool = False) -> list[Domain]:
    if ontology:
        if not data:
            raise SystemExit("--data is required together with --ontology.")
        path = Path(ontology)
        service = OntologyService.from_paths(path, data, strict=strict)
        return [Domain("custom", service.ontology.ontology, service, path)]
    domains = []
    for name in BUILTIN_DOMAINS:
        path = PROJECT_ROOT / "templates" / name / "ontology.yaml"
        service = OntologyService.from_paths(path, PROJECT_ROOT / "examples" / name, strict=strict)
        domains.append(Domain(name, name.capitalize(), service, path))
    return domains


class App:
    """The JSON API, kept apart from the HTTP handler so it is easy to test."""

    def __init__(self, domains: list[Domain], default: str | None = None):
        if not domains:
            raise ValueError("At least one domain is required.")
        self.domains = {d.id: d for d in domains}
        self.default = default if default in self.domains else domains[0].id

    def domain(self, domain_id: str | None) -> Domain:
        d = self.domains.get(domain_id or self.default)
        if d is None:
            raise RequestError(f"Unknown domain '{domain_id}'.", 404)
        return d

    def list_domains(self) -> dict:
        return {"default": self.default, "version": __version__,
                "domains": [{"id": d.id, "label": d.label} for d in self.domains.values()]}

    def state(self, domain_id: str | None) -> dict:
        d = self.domain(domain_id)
        yaml_text = None
        if d.yaml_path and d.yaml_path.is_file():
            yaml_text = d.yaml_path.read_text(encoding="utf-8")
        return clean({"id": d.id, "label": d.label,
                      "ontology": d.service.ontology.model_dump(mode="json"),
                      "overview": d.service.overview(), "metrics": d.service.list_metrics(),
                      "yaml": yaml_text})

    def call(self, body: dict) -> dict:
        if not isinstance(body, dict):
            raise RequestError("The request body must be a JSON object.")
        tool = body.get("tool")
        handler = TOOLS.get(tool) if isinstance(tool, str) else None
        if handler is None:
            raise RequestError(f"Unknown tool '{tool}'. Available: {sorted(TOOLS)}", 404)
        args = body.get("args") or {}
        if not isinstance(args, dict):
            raise RequestError("'args' must be an object.")
        try:
            return {"result": clean(handler(self.domain(body.get("domain")).service, args))}
        except RequestError:
            raise
        except (ValueError, KeyError) as exc:  # expected problems an agent could also hit
            return {"result": {"error": str(exc).strip("'\"")}}

    def rows(self, domain_id: str | None, concept_name: str, limit: int) -> dict:
        d = self.domain(domain_id)
        concept = next((c for c in d.service.ontology.concepts if c.name == concept_name), None)
        if concept is None:
            raise RequestError(f"Unknown concept '{concept_name}'.", 404)
        frame = d.service.frames.get(concept.name)
        limit = max(1, min(limit, MAX_ROWS))
        total = 0 if frame is None else len(frame)
        records = [] if frame is None else frames_to_records({concept.name: frame.head(limit)})[concept.name]
        key = next((p.name for p in concept.properties if p.key), None)
        return clean({"concept": concept.name, "key": key, "columns": [p.name for p in concept.properties],
                      "rows": records, "total": total, "truncated": total > limit})


# ---------------------------------------------------------------------------- HTTP
def _host_name(header: str) -> str:
    header = (header or "").strip().lower()
    if header.startswith("["):
        return header.split("]")[0] + "]"
    return header.rsplit(":", 1)[0] if ":" in header else header


def make_handler(app: App, restrict_hosts: bool):
    index_path = STATIC_DIR / "index.html"

    class Handler(BaseHTTPRequestHandler):
        server_version = "OntologyWeb/" + __version__

        def log_message(self, *args):  # keep the terminal quiet
            pass

        def _send(self, status: int, payload, content_type: str = "application/json"):
            body = payload if isinstance(payload, bytes) else (
                payload.encode("utf-8") if isinstance(payload, str) else
                json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"))
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def _guard(self):
            if restrict_hosts and _host_name(self.headers.get("Host", "")) not in LOCAL_HOSTS:
                raise RequestError("Requests must use a localhost address.", 403)

        def _run(self, action):
            try:
                self._guard()
                self._send(200, action())
            except RequestError as exc:
                self._send(exc.status, {"error": str(exc)})
            except Exception as exc:  # never leak a stack trace to the page
                print(f"[web] {type(exc).__name__}: {exc}", file=sys.stderr)
                self._send(500, {"error": f"The server could not complete the request ({type(exc).__name__})."})

        def do_GET(self):
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path in ("/", "/index.html"):
                try:
                    self._guard()
                    self._send(200, index_path.read_bytes(), "text/html")
                except RequestError as exc:
                    self._send(exc.status, {"error": str(exc)})
                return
            if url.path == "/api/domains":
                return self._run(app.list_domains)
            if url.path == "/api/state":
                return self._run(lambda: app.state(query.get("domain")))
            if url.path == "/api/data":
                def rows():
                    try:
                        limit = int(query.get("limit", 100))
                    except ValueError:
                        raise RequestError("'limit' must be a number.") from None
                    return app.rows(query.get("domain"), query.get("concept", ""), limit)
                return self._run(rows)
            self._send(404, {"error": "Not found."})

        def do_POST(self):
            def call():
                if self.path != "/api/call":
                    raise RequestError("Not found.", 404)
                if not (self.headers.get("Content-Type") or "").lower().startswith("application/json"):
                    raise RequestError("Content-Type must be application/json.", 415)
                try:
                    length = int(self.headers.get("Content-Length", 0))
                except ValueError:
                    raise RequestError("Invalid Content-Length.") from None
                if length > MAX_BODY_BYTES:
                    raise RequestError("The request is too large.", 413)
                try:
                    body = json.loads(self.rfile.read(length) or b"{}")
                except json.JSONDecodeError:
                    raise RequestError("The request body is not valid JSON.") from None
                return app.call(body)
            self._run(call)

    return Handler


def create_server(app: App, host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    restrict = host in {"127.0.0.1", "localhost", "::1"}
    return ThreadingHTTPServer((host, port), make_handler(app, restrict))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m ontology_framework.web",
                                     description="Browser interface for the Business Ontology Framework")
    parser.add_argument("--domain", choices=BUILTIN_DOMAINS, help="domain shown first (default: retail)")
    parser.add_argument("--ontology", help="path to your own ontology.yaml (use together with --data)")
    parser.add_argument("--data", help="folder with the CSV files for --ontology")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--strict", action="store_true", help="refuse to start if the data has broken references")
    parser.add_argument("--open", action="store_true", help="open the page in your browser")
    args = parser.parse_args(argv)

    domains = load_domains(args.ontology, args.data, args.strict)
    app = App(domains, default=args.domain or domains[0].id)
    try:
        server = create_server(app, args.host, args.port)
    except OSError as exc:
        raise SystemExit(f"Cannot listen on {args.host}:{args.port} ({exc}). Try another port with --port 8010.") from None

    url = f"http://{args.host}:{server.server_address[1]}"
    print(f"Business Ontology Framework {__version__}: browser interface")
    print(f"Domains: {', '.join(app.domains)}")
    print(f"Open {url}   (Ctrl+C to stop)")
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        print("Warning: this server has no login. Only expose it on a network you trust.")
    if args.open:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
