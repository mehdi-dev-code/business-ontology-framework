from decimal import Decimal

import duckdb
import pandas as pd

from ..query.planner import ALLOWED_OPERATORS, QueryPlan, QueryPlanner
from ..query.values import prepare_value


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _python(value):
    """Plain JSON-friendly Python value from a DuckDB result cell."""
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "item"):
        return value.item()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


class MetricEngine:
    """Run the aggregations declared in the ontology, including questions that span several concepts.

    The QueryPlanner decides *what* to join (from the declared relationships); this class compiles the plan
    into one SQL statement. Only declared metrics, ontology properties, allowlisted operators and generated
    table handles reach SQL; every filter value is a bound parameter that was type-checked during planning.
    """

    ALLOWED_FILTER_OPERATORS = ALLOWED_OPERATORS

    def __init__(self, ontology, dataframes: dict[str, pd.DataFrame]):
        self.ontology = ontology
        self.dataframes = dataframes
        self.planner = QueryPlanner(ontology)

    def _prepare_value(self, prop_type: str, operator: str, value):  # kept for backwards compatibility
        return prepare_value(prop_type, operator, value)

    # ------------------------------------------------------------------ compile
    @staticmethod
    def _predicate(alias: str, cond) -> str:
        column = f"{alias}.{_quote(cond.property)}"
        if cond.operator == "contains":
            return f"CAST({column} AS VARCHAR) ILIKE {cond.placeholder}"
        return f"{column} {'<>' if cond.operator == '!=' else cond.operator} {cond.placeholder}"

    def _where(self, plan: QueryPlan, tables: dict[str, str]) -> tuple[list[str], list]:
        """One condition per filter group. A related concept becomes a nested EXISTS (semi-join), so a base
        row is never counted twice however many related rows match."""
        clauses: list[str] = []
        params: list = []

        def exists(path, conds, group, hop_index, parent_alias) -> str:
            hop = path.hops[hop_index]
            alias = f"f{group}_{hop_index}"
            parts = [f"{parent_alias}.{_quote(hop.from_property)} = {alias}.{_quote(hop.to_property)}"]
            if hop_index == len(path.hops) - 1:
                for cond in conds:
                    parts.append(self._predicate(alias, cond))
                    params.append(cond.bound)
            else:
                parts.append(exists(path, conds, group, hop_index + 1, alias))
            return f"EXISTS (SELECT 1 FROM {tables[hop.to_concept]} AS {alias} WHERE {' AND '.join(parts)})"

        for group, (path, conds) in enumerate(plan.filter_groups()):
            if not path.hops:
                for cond in conds:
                    clauses.append(self._predicate("b", cond))
                    params.append(cond.bound)
            else:
                clauses.append(exists(path, conds, group, 0, "b"))
        return clauses, params

    def _compile(self, plan: QueryPlan, tables: dict[str, str]):
        metric = plan.metric
        aggregate = "COUNT(*)" if metric.aggregation == "COUNT" else f"{metric.aggregation}(b.{_quote(metric.property)})"
        base = f"{tables[plan.base_concept]} AS b"
        clauses, params = self._where(plan, tables)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        if not plan.group_by:
            return f"SELECT {aggregate} AS result FROM {base}{where}", params, None

        selects, joins = [], []
        for i, key in enumerate(plan.group_by):
            parent = "b"
            for j, hop in enumerate(key.path.hops):
                alias = f"g{i}_{j}"
                joins.append(f"LEFT JOIN {tables[hop.to_concept]} AS {alias} "
                             f"ON {parent}.{_quote(hop.from_property)} = {alias}.{_quote(hop.to_property)}")
                parent = alias
            selects.append(f"{parent}.{_quote(key.property)} AS {_quote(f'g{i}')}")
        n = len(plan.group_by)
        sql = (f"SELECT {', '.join(selects)}, {aggregate} AS result, COUNT(*) AS row_count "
               f"FROM {base} {' '.join(joins)}{where} "
               f"GROUP BY {', '.join(str(i + 1) for i in range(n))} "
               f"ORDER BY {', '.join(f'{i + 1} NULLS LAST' for i in range(n))}")
        guard = f"SELECT COUNT(*) FROM {base}{where}"  # rows that pass the filters, before any join
        return sql, params, guard

    # ------------------------------------------------------------------ execute
    def plan(self, metric_name: str, filters: list | None = None, group_by: list | None = None) -> QueryPlan:
        return self.planner.plan(metric_name, filters, group_by)

    def execute(self, metric_name: str, filters: list[dict] | None = None, group_by: list | None = None):
        filters = filters or []
        plan = self.planner.plan(metric_name, filters, group_by)
        metric = plan.metric

        con = duckdb.connect(database=":memory:")
        try:
            tables: dict[str, str] = {}
            for i, concept in enumerate(plan.concepts()):
                df = self.dataframes.get(concept)
                if df is None:
                    raise ValueError(f"No loaded data for concept '{concept}' needed by this query")
                tables[concept] = f"src_{i}"
                con.register(tables[concept], df)

            sql, params, guard = self._compile(plan, tables)
            result = {"metric": metric.name, "concept": metric.concept, "aggregation": metric.aggregation,
                      "property": metric.property, "filters": filters, "plan": plan.to_dict()}
            if guard is None:
                result["value"] = _python(con.execute(sql, params).fetchone()[0])
                return result

            rows = con.execute(sql, params).fetchall()
            expected = con.execute(guard, params).fetchone()[0]
            if sum(r[-1] for r in rows) != expected:
                raise ValueError(
                    "The data breaks the declared cardinality of a relationship used for grouping (some rows match "
                    "more than one related row), so the grouped result would be wrong. Fix the data or the "
                    "relationship's cardinality.")
            labels = [k.label() for k in plan.group_by]
            result["group_by"] = labels
            result["groups"] = [{**{label: _python(r[i]) for i, label in enumerate(labels)},
                                 "value": _python(r[len(labels)])} for r in rows]
            return result
        finally:
            con.close()
