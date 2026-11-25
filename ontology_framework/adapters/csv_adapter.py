from pathlib import Path

import pandas as pd

from ..ontology.models import OntologyDefinition


def _coerce_series(series: pd.Series, kind: str, label: str) -> pd.Series:
    try:
        if kind == "integer":
            return pd.to_numeric(series, errors="raise").astype("Int64")
        if kind == "number":
            return pd.to_numeric(series, errors="raise")
        if kind == "boolean":
            mapping = {"true": True, "false": False, "1": True, "0": False}
            return series.map(lambda x: mapping.get(str(x).strip().lower(), x)).astype("boolean")
        if kind in {"date", "datetime"}:
            return pd.to_datetime(series, errors="raise")
    except Exception as exc:
        raise ValueError(f"Column '{label}' cannot be converted to type '{kind}': {exc}") from exc
    return series.astype("string")


def load_csv_sources(ontology: OntologyDefinition, data_dir: str | Path) -> dict[str, pd.DataFrame]:
    """Load one CSV per mapped concept, check columns/keys and convert to the declared types."""
    data_dir = Path(data_dir).resolve()
    loaded: dict[str, pd.DataFrame] = {}
    concepts = {c.name: c for c in ontology.concepts}
    for concept_name, mapping in ontology.mappings.items():
        candidate = (data_dir / mapping.source).resolve()
        if data_dir not in candidate.parents and candidate != data_dir:
            raise ValueError(f"Unsafe source path for '{concept_name}': {mapping.source}")
        if not candidate.is_file():
            raise FileNotFoundError(f"CSV for concept '{concept_name}' not found: {candidate}")
        # Read everything as text first so identifiers such as "007" keep their leading zeros;
        # declared property types are applied afterwards.
        df = pd.read_csv(candidate, dtype=str)
        df.columns = [str(c).strip() for c in df.columns]
        concept = concepts[concept_name]
        required = {p.name for p in concept.properties}
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"{candidate.name} is missing columns for '{concept_name}': {sorted(missing)}")
        key_prop = next(p.name for p in concept.properties if p.key)
        if df[key_prop].isna().any():
            raise ValueError(f"Key column '{key_prop}' in {candidate.name} contains empty values.")
        if df[key_prop].duplicated().any():
            raise ValueError(f"Key column '{key_prop}' in {candidate.name} contains duplicate values.")
        for prop in concept.properties:
            df[prop.name] = _coerce_series(df[prop.name], prop.type, f"{concept_name}.{prop.name}")
        loaded[concept_name] = df
    return loaded


def _clean_value(value):
    """Plain, JSON-friendly Python value: missing -> None, Timestamp -> ISO text, numpy -> Python."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat() if value == value.normalize() else value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    return value


def frames_to_records(frames: dict[str, pd.DataFrame]) -> dict[str, list[dict]]:
    """Convert loaded DataFrames into plain records for the graph builder and for JSON output."""
    return {name: [{k: _clean_value(v) for k, v in row.items()} for row in df.to_dict(orient="records")]
            for name, df in frames.items()}
