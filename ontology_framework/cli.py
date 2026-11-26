import argparse
import re
from pathlib import Path

from . import __version__
from .adapters.csv_adapter import load_csv_sources
from .ontology.loader import load_ontology
from .ontology.validator import validate_ontology
from .service import OntologyService

ROOT = Path(__file__).resolve().parents[1]
FILTER_RE = re.compile(r"^\s*([\w.]+)\s*(>=|<=|!=|=|>|<|~)\s*(.+?)\s*$")


def parse_filter(text: str) -> dict:
    """'total>3000' -> {property: total, operator: >, value: 3000}; '~' means contains."""
    m = FILTER_RE.match(text)
    if not m:
        raise SystemExit(f"Cannot read filter '{text}'. Use property<operator>value, e.g. total>3000 or region~pun; use Concept.property for related concepts")
    prop, op, value = m.groups()
    return {"property": prop, "operator": "contains" if op == "~" else op, "value": value}


def _paths(args):
    """Return (ontology_path, data_dir or None) from --domain or --ontology/--data."""
    if args.domain:
        return ROOT / "templates" / args.domain / "ontology.yaml", ROOT / "examples" / args.domain
    if args.ontology:
        return Path(args.ontology), Path(args.data) if args.data else None
    raise SystemExit("Give --domain retail|healthcare|education, or --ontology (and --data).")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="ontology-framework", description="Business Ontology Framework CLI")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("validate", "Validate an ontology (and its CSV files if --data/--domain is given)"),
                            ("demo", "Build the graph and run the metrics")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--domain", choices=["retail", "healthcare", "education"],
                       help="use the bundled template and example data")
        p.add_argument("--ontology")
        p.add_argument("--data")
        if name == "demo":
            p.add_argument("--metric", help="run only this metric (default: all)")
            p.add_argument("--filter", action="append", default=[], help="e.g. total>3000 or Customer.region=Punjab (repeatable)")
            p.add_argument("--group-by", action="append", default=[], dest="group_by",
                           help="e.g. Customer.region (repeatable; needs --metric)")
            p.add_argument("--explain", action="store_true", help="show the query plan without running it (needs --metric)")
            p.add_argument("--strict", action="store_true", help="fail on broken references in the data")
    args = parser.parse_args(argv)

    ontology_path, data_dir = _paths(args)
    if args.command == "demo" and data_dir is None:
        raise SystemExit("demo needs data: use --domain, or --ontology together with --data.")

    ontology = load_ontology(ontology_path)
    errors = validate_ontology(ontology)
    if errors:
        print("Validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"Ontology '{ontology.ontology}' is valid.")

    if args.command == "validate":
        if data_dir:
            frames = load_csv_sources(ontology, data_dir)
            print("CSV files OK: " + ", ".join(f"{k} ({len(v)} rows)" for k, v in frames.items()))
        return 0

    service = OntologyService(ontology, load_csv_sources(ontology, data_dir), strict=args.strict)
    print("\nGraph summary:")
    print(service.store.summary())
    for warning in service.warnings:
        print(f"WARNING: {warning}")
    filters = [parse_filter(f) for f in args.filter]
    names = [args.metric] if args.metric else [m.name for m in ontology.metrics]
    for name in names:
        result = service.get_metric(name, filters if args.metric else [], args.group_by if args.metric else None,
                                    explain_only=args.explain and bool(args.metric))
        print(f"\n{name}:")
        plan = result.pop("plan", None)
        print(result)
        if "error" in result:
            return 1
        if plan and (plan["filters"] or plan["group_by"]):
            print("Plan:")
            for line in plan["explanation"]:
                print(f"  - {line}")
    if (filters or args.group_by or args.explain) and not args.metric:
        print("\n(--filter, --group-by and --explain are only applied together with --metric)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
