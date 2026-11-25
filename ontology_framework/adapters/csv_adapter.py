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
            return series.map(lambda x: mapping[str(x).strip().lower()] if str(x).strip().lower() in mapping else x).astype("boolean")
        if kind in {"date", "datetime"}:
            return pd.to_datetime(series, errors="raise")
    except Exception as exc:
        raise ValueError(f"Column '{label}' cannot be converted to type '{kind}': {exc}") from exc
    return series.astype("string")

def load_csv_sources(ontology: OntologyDefinition, data_dir: str | Path) -> dict[str, pd.DataFrame]:
    data_dir = Path(data_dir).resolve()
    loaded: dict[str, pd.DataFrame] = {}
    for concept_name, mapping in ontology.mappings.items():
        candidate = (data_dir / mapping.source).resolve()
        if data_dir not in candidate.parents and candidate != data_dir:
            raise ValueError(f"Unsafe source path for '{concept_name}': {mapping.source}")
        if not candidate.is_file():
            raise FileNotFoundError(f"CSV for concept '{concept_name}' not found: {candidate}")
        df = pd.read_csv(candidate)
        concept = next(c for c in ontology.concepts if c.name == concept_name)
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
