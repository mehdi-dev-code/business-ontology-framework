from pathlib import Path

import pytest

from ontology_framework.adapters.csv_adapter import frames_to_records, load_csv_sources
from ontology_framework.ontology.loader import load_ontology

ROOT = Path(__file__).resolve().parents[1]
YAML = """ontology: t
concepts:
  - name: Thing
    properties:
      - {name: id, type: string, key: true}
      - {name: qty, type: integer}
      - {name: price, type: number}
      - {name: day, type: date}
      - {name: ok, type: boolean}
mappings:
  Thing: {source: things.csv}
"""


def make(tmp_path, csv_text):
    (tmp_path / "o.yaml").write_text(YAML)
    (tmp_path / "things.csv").write_text(csv_text)
    return load_ontology(tmp_path / "o.yaml")


def test_types_are_applied_and_ids_keep_leading_zeros(tmp_path):
    o = make(tmp_path, "id,qty,price,day,ok\n007,3,1.5,2026-02-03,true\n010,4,2,2026-02-04,0\n")
    rows = frames_to_records(load_csv_sources(o, tmp_path))["Thing"]
    assert rows[0] == {"id": "007", "qty": 3, "price": 1.5, "day": "2026-02-03", "ok": True}
    assert rows[1]["id"] == "010" and rows[1]["ok"] is False


def test_missing_values_become_none(tmp_path):
    o = make(tmp_path, "id,qty,price,day,ok\nA,,,,\n")
    row = frames_to_records(load_csv_sources(o, tmp_path))["Thing"][0]
    assert row == {"id": "A", "qty": None, "price": None, "day": None, "ok": None}


def test_records_are_json_serialisable(tmp_path):
    import json
    o = make(tmp_path, "id,qty,price,day,ok\nA,1,2.5,2026-01-01,true\nB,,,,\n")
    json.dumps(frames_to_records(load_csv_sources(o, tmp_path)))


@pytest.mark.parametrize("csv_text,message", [
    ("id,qty,price,day\nA,1,1,2026-01-01\n", "missing columns"),
    ("id,qty,price,day,ok\nA,1,1,2026-01-01,true\nA,2,1,2026-01-01,true\n", "duplicate"),
    ("id,qty,price,day,ok\n,1,1,2026-01-01,true\n", "empty"),
    ("id,qty,price,day,ok\nA,x,1,2026-01-01,true\n", "cannot be converted"),
    ("id,qty,price,day,ok\nA,1.5,1,2026-01-01,true\n", "cannot be converted"),
    ("id,qty,price,day,ok\nA,1,1,not-a-date,true\n", "cannot be converted"),
])
def test_bad_csv_is_rejected_with_clear_message(tmp_path, csv_text, message):
    o = make(tmp_path, csv_text)
    with pytest.raises(ValueError, match=message):
        load_csv_sources(o, tmp_path)


def test_missing_file(tmp_path):
    o = make(tmp_path, "id\n")
    (tmp_path / "things.csv").unlink()
    with pytest.raises(FileNotFoundError):
        load_csv_sources(o, tmp_path)


def test_path_traversal_is_rejected(tmp_path):
    (tmp_path / "data").mkdir()
    o = make(tmp_path, "id,qty,price,day,ok\nA,1,1,2026-01-01,true\n")
    o.mappings["Thing"].source = "../things.csv"
    with pytest.raises(ValueError, match="Unsafe"):
        load_csv_sources(o, tmp_path / "data")
