from pathlib import Path
import duckdb
import pandas as pd

class MetricEngine:
    ALLOWED_FILTER_OPERATORS = {"=", "!=", ">", ">=", "<", "<=", "contains"}

    def __init__(self, ontology, dataframes: dict[str, pd.DataFrame]):
        self.ontology = ontology
        self.dataframes = dataframes

    def execute(self, metric_name: str, filters: list[dict] | None = None):
        metric = next((m for m in self.ontology.metrics if m.name.lower() == metric_name.lower()), None)
        if metric is None:
            raise ValueError(f"Unknown metric: {metric_name}")
        filters = filters or []
        df = self.dataframes.get(metric.concept)
        if df is None:
            raise ValueError(f"No loaded data for metric concept '{metric.concept}'")
        allowed = {p.name for p in next(c for c in self.ontology.concepts if c.name == metric.concept).properties}
        where, params = [], []
        for item in filters:
            column, operator, value = item.get("property"), item.get("operator"), item.get("value")
            if column not in allowed:
                raise ValueError(f"Filter property '{column}' is not defined on '{metric.concept}'")
            if operator not in self.ALLOWED_FILTER_OPERATORS:
                raise ValueError(f"Unsupported filter operator: {operator}")
            quoted_col = '"' + column.replace('"', '""') + '"'
            if operator == "contains":
                where.append(f"CAST({quoted_col} AS VARCHAR) ILIKE ?")
                params.append(f"%{value}%")
            else:
                sql_op = "<>" if operator == "!=" else operator
                where.append(f"{quoted_col} {sql_op} ?")
                params.append(value)

        con = duckdb.connect(database=":memory:")
        try:
            con.register("source_data", df)
            agg = "COUNT(*)" if metric.aggregation == "COUNT" else f'{metric.aggregation}("{metric.property}")'
            sql = f"SELECT {agg} AS result FROM source_data"
            if where:
                sql += " WHERE " + " AND ".join(where)
            result = con.execute(sql, params).fetchone()[0]
            return {"metric": metric.name, "concept": metric.concept, "aggregation": metric.aggregation,
                    "property": metric.property, "filters": filters, "value": result}
        finally:
            con.close()
