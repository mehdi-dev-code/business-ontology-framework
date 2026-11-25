from decimal import Decimal

import duckdb
import pandas as pd


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


class MetricEngine:
    """Run the aggregations declared in the ontology. Nothing but declared metrics, properties and
    operators reaches SQL; every filter value is a bound parameter."""

    ALLOWED_FILTER_OPERATORS = {"=", "!=", ">", ">=", "<", "<=", "contains"}

    def __init__(self, ontology, dataframes: dict[str, pd.DataFrame]):
        self.ontology = ontology
        self.dataframes = dataframes

    def _prepare_value(self, prop_type: str, operator: str, value):
        """Return (sql_placeholder, bound_value) with the value checked against the property type."""
        if operator == "contains":
            return "?", f"%{value}%"
        if prop_type in {"integer", "number"}:
            if isinstance(value, bool):
                raise ValueError("Filter value must be a number, not a boolean.")
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"Filter value {value!r} is not a number.") from None
            return "?", int(number) if prop_type == "integer" and number.is_integer() else number
        if prop_type in {"date", "datetime"}:
            try:
                parsed = pd.to_datetime(value)
            except (TypeError, ValueError):
                raise ValueError(f"Filter value {value!r} is not a valid {prop_type}.") from None
            if prop_type == "date":
                return "CAST(? AS DATE)", parsed.date().isoformat()
            return "CAST(? AS TIMESTAMP)", parsed.isoformat()
        return "?", value

    def execute(self, metric_name: str, filters: list[dict] | None = None):
        metric = next((m for m in self.ontology.metrics if m.name.lower() == metric_name.lower()), None)
        if metric is None:
            raise ValueError(f"Unknown metric: {metric_name}")
        filters = filters or []
        df = self.dataframes.get(metric.concept)
        if df is None:
            raise ValueError(f"No loaded data for metric concept '{metric.concept}'")
        props = {p.name: p for p in next(c for c in self.ontology.concepts if c.name == metric.concept).properties}
        where, params = [], []
        for item in filters:
            if not isinstance(item, dict):
                raise ValueError("Each filter must be an object with property, operator and value.")
            column, operator, value = item.get("property"), item.get("operator"), item.get("value")
            if column not in props:
                raise ValueError(f"Filter property '{column}' is not defined on '{metric.concept}'. "
                                 f"Allowed: {sorted(props)}")
            if operator not in self.ALLOWED_FILTER_OPERATORS:
                raise ValueError(f"Unsupported filter operator: {operator}. "
                                 f"Allowed: {sorted(self.ALLOWED_FILTER_OPERATORS)}")
            placeholder, bound = self._prepare_value(props[column].type, operator, value)
            if operator == "contains":
                where.append(f"CAST({_quote(column)} AS VARCHAR) ILIKE {placeholder}")
            else:
                where.append(f"{_quote(column)} {'<>' if operator == '!=' else operator} {placeholder}")
            params.append(bound)

        con = duckdb.connect(database=":memory:")
        try:
            con.register("source_data", df)
            agg = "COUNT(*)" if metric.aggregation == "COUNT" else f"{metric.aggregation}({_quote(metric.property)})"
            sql = f"SELECT {agg} AS result FROM source_data"
            if where:
                sql += " WHERE " + " AND ".join(where)
            result = con.execute(sql, params).fetchone()[0]
            if isinstance(result, Decimal):
                result = float(result)
            elif hasattr(result, "item"):
                result = result.item()
            elif hasattr(result, "isoformat"):
                result = result.isoformat()
            return {"metric": metric.name, "concept": metric.concept, "aggregation": metric.aggregation,
                    "property": metric.property, "filters": filters, "value": result}
        finally:
            con.close()
