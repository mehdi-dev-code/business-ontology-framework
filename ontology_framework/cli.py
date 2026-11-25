import argparse
from pathlib import Path
from .ontology.loader import load_ontology
from .ontology.validator import validate_ontology
from .adapters.csv_adapter import load_csv_sources
from .graph.builder import GraphBuilder
from .metrics.engine import MetricEngine

def main():
    parser = argparse.ArgumentParser(description="Business Ontology Framework CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="Validate an ontology YAML file")
    validate.add_argument("--ontology", required=True)
    demo = sub.add_parser("demo", help="Run the retail demo")
    demo.add_argument("--ontology", required=True)
    demo.add_argument("--data", required=True)
    args = parser.parse_args()

    ontology = load_ontology(args.ontology)
    errors = validate_ontology(ontology)
    if errors:
        print("Validation failed:")
        for error in errors:
            print(f"- {error}")
        raise SystemExit(1)
    print(f"Ontology '{ontology.ontology}' is valid.")

    if args.command == "demo":
        frames = load_csv_sources(ontology, args.data)
        store = GraphBuilder(ontology).build({k: v.to_dict(orient="records") for k, v in frames.items()})
        print("\nGraph Summary:")
        print(store.summary())

        engine = MetricEngine(ontology, frames)

        print("\nRevenue:")
        print(engine.execute("Revenue"))

        print("\nRevenue for orders above 3000:")
        print(
            engine.execute(
                "Revenue",
                [{"property": "total", "operator": ">", "value": 3000}],
            )
        )


if __name__ == "__main__":
    main()
