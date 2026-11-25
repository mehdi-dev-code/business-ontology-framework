from pathlib import Path

import pytest

pytest.importorskip("rapidfuzz")
pytest.importorskip("duckdb")

from ontology_framework.cli import main, parse_filter  # noqa: E402
from ontology_framework.service import OntologyService  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOMAINS = {"retail": ("Revenue", 15200), "healthcare": ("AppointmentCount", 7), "education": ("EnrollmentCount", 8)}


@pytest.mark.parametrize("domain", DOMAINS)
def test_each_bundled_domain_loads_builds_and_runs_its_metric(domain):
    svc = OntologyService.from_paths(ROOT / f"templates/{domain}/ontology.yaml", ROOT / f"examples/{domain}")
    assert svc.warnings == []
    metric, expected = DOMAINS[domain]
    assert svc.get_metric(metric)["value"] == expected


def test_education_many_to_many_path_goes_through_enrollment():
    svc = OntologyService.from_paths(ROOT / "templates/education/ontology.yaml", ROOT / "examples/education")
    assert svc.find_path("Student", "Course")["concepts"] == ["Student", "Enrollment", "Course"]


def test_cli_validate_and_demo(capsys):
    assert main(["validate", "--domain", "healthcare"]) == 0
    assert "CSV files OK" in capsys.readouterr().out
    assert main(["demo", "--domain", "retail"]) == 0
    out = capsys.readouterr().out
    assert "'node_count': 10" in out and "15200" in out
    assert main(["demo", "--domain", "retail", "--metric", "Revenue", "--filter", "total>3000"]) == 0
    assert "12700" in capsys.readouterr().out


def test_cli_validate_reports_errors(tmp_path, capsys):
    bad = tmp_path / "o.yaml"
    bad.write_text("ontology: x\nconcepts:\n  - name: A\n    properties:\n      - {name: a}\n")
    assert main(["validate", "--ontology", str(bad)]) == 1
    assert "exactly one key" in capsys.readouterr().out


def test_cli_demo_needs_data():
    with pytest.raises(SystemExit):
        main(["demo", "--ontology", str(ROOT / "templates/retail/ontology.yaml")])


def test_parse_filter():
    assert parse_filter("total>3000") == {"property": "total", "operator": ">", "value": "3000"}
    assert parse_filter("region~pun")["operator"] == "contains"
    assert parse_filter("status != done")["operator"] == "!="
    with pytest.raises(SystemExit):
        parse_filter("nonsense")
