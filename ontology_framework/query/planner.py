"""Relationship-aware query planner.

Pure reasoning over the ontology: it needs no data and runs no SQL. Given a metric, filters and group keys
(each possibly on a *different* concept than the metric's) it discovers the join path through the declared
relationships, checks fan-out safety, validates operators and values, and returns a ``QueryPlan`` that the
MetricEngine compiles into one parameterized statement. See docs/QUERY_PLANNER.md.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from ..ontology.models import MetricDefinition, OntologyDefinition, PropertyDefinition
from ..semantic.resolver import TermResolver
from .values import prepare_value

ALLOWED_OPERATORS = {"=", "!=", ">", ">=", "<", "<=", "contains", "in"}


class PlanningError(ValueError):
    """The request cannot be turned into a safe query (unknown term, no path, unsafe grouping, ...)."""


@dataclass(frozen=True)
class Hop:
    """One step along a relationship, in traversal order."""
    relationship: str
    from_concept: str
    to_concept: str
    from_property: str   # join column on from_concept
    to_property: str     # join column on to_concept
    direction: str       # "out": walked as declared (from -> to); "in": walked backwards
    to_many: bool        # one departing row can match several arriving rows

    def describe(self) -> str:
        arrow = f"-[{self.relationship}]->" if self.direction == "out" else f"<-[{self.relationship}]-"
        return f"{self.from_concept} {arrow} {self.to_concept}"


@dataclass(frozen=True)
class JoinPath:
    start: str
    hops: tuple[Hop, ...] = ()

    @property
    def end(self) -> str:
        return self.hops[-1].to_concept if self.hops else self.start

    @property
    def to_one(self) -> bool:
        return not any(h.to_many for h in self.hops)

    @property
    def relationships(self) -> list[str]:
        return [h.relationship for h in self.hops]

    def describe(self) -> str:
        text = self.start
        for h in self.hops:
            arrow = f"-[{h.relationship}]->" if h.direction == "out" else f"<-[{h.relationship}]-"
            text += f" {arrow} {h.to_concept}"
        return text


@dataclass(frozen=True)
class Condition:
    concept: str
    property: str
    operator: str
    value: object
    placeholder: str      # SQL placeholder for the already type-checked value
    bound: object         # the value to bind
    path: JoinPath        # from the metric's concept to ``concept``

    def label(self) -> str:
        return f"{self.concept}.{self.property}"


@dataclass(frozen=True)
class GroupKey:
    concept: str
    property: str
    path: JoinPath

    def label(self) -> str:
        return f"{self.concept}.{self.property}"


@dataclass
class FilterNode:
    """One concept in the filter tree. Conditions on a concept and on concepts reached *through* it all
    become one nested EXISTS, so they must hold for the same row of that concept."""
    concept: str
    hop: Hop | None = None
    conditions: list[Condition] = field(default_factory=list)
    children: list["FilterNode"] = field(default_factory=list)

    def child_for(self, hop: Hop) -> "FilterNode":
        for child in self.children:
            if (child.hop.relationship, child.hop.direction, child.concept) == (hop.relationship, hop.direction, hop.to_concept):
                return child
        child = FilterNode(hop.to_concept, hop)
        self.children.append(child)
        return child


@dataclass
class QueryPlan:
    metric: MetricDefinition
    base_concept: str
    conditions: list[Condition] = field(default_factory=list)
    group_by: list[GroupKey] = field(default_factory=list)

    def filter_groups(self) -> list[tuple[JoinPath, list[Condition]]]:
        """Conditions that reach the same concept through the same hops share one EXISTS."""
        groups: dict[tuple, tuple[JoinPath, list[Condition]]] = {}
        for c in self.conditions:
            key = (c.concept, tuple((h.relationship, h.direction) for h in c.path.hops))
            groups.setdefault(key, (c.path, []))[1].append(c)
        return list(groups.values())

    def filter_tree(self) -> FilterNode:
        """Filters arranged by the hops they share (root = the metric's own concept)."""
        root = FilterNode(self.base_concept)
        for c in self.conditions:
            node = root
            for hop in c.path.hops:
                node = node.child_for(hop)
            node.conditions.append(c)
        return root

    def concepts(self) -> list[str]:
        """Every concept whose data the query needs, base first."""
        seen = [self.base_concept]
        for path in [p for p, _ in self.filter_groups()] + [g.path for g in self.group_by]:
            for h in path.hops:
                if h.to_concept not in seen:
                    seen.append(h.to_concept)
        return seen

    def explain(self) -> list[str]:
        m = self.metric
        target = "*" if m.aggregation == "COUNT" else f"{self.base_concept}.{m.property}"
        lines = [f"Metric {m.name} = {m.aggregation}({target}); base concept {self.base_concept}."]
        for path, conds in self.filter_groups():
            where = " AND ".join(f"{c.label()} {c.operator} {c.value!r}" for c in conds)
            if path.hops:
                lines.append(f"Filter {where}: reach {path.end} from {self.base_concept} via {path.describe()} "
                             f"(each {self.base_concept} row counts once, if any related {path.end} matches).")
            else:
                lines.append(f"Filter {where}: property of the metric's own concept.")
        def same_row_notes(node: FilterNode) -> None:
            branches = [c.label() for c in node.conditions] + [f"filters on {ch.concept}" for ch in node.children]
            if node.hop is not None and len(branches) >= 2:
                lines.append(f"These must hold for the same {node.concept} row: {', '.join(branches)}.")
            for child in node.children:
                same_row_notes(child)

        same_row_notes(self.filter_tree())
        for g in self.group_by:
            how = f" via {g.path.describe()}" if g.path.hops else ""
            lines.append(f"Group by {g.label()}{how}.")
        return lines

    def to_dict(self) -> dict:
        return {
            "metric": self.metric.name, "base_concept": self.base_concept,
            "filters": [{"property": c.label(), "operator": c.operator, "value": c.value,
                         "path": c.path.describe(), "relationships": c.path.relationships}
                        for c in self.conditions],
            "group_by": [{"property": g.label(), "path": g.path.describe(), "relationships": g.path.relationships}
                         for g in self.group_by],
            "explanation": self.explain(),
        }


class QueryPlanner:
    def __init__(self, ontology: OntologyDefinition):
        self.ontology = ontology
        self.concepts = {c.name: c for c in ontology.concepts}
        self.resolver = TermResolver(ontology)
        self._relationship_names = {r.name.lower(): r.name for r in ontology.relationships}
        self._adjacent: dict[str, list[Hop]] = {}
        for r in ontology.relationships:
            many_forward = r.cardinality in {"one-to-many", "many-to-many"}
            many_backward = r.cardinality in {"many-to-one", "many-to-many"}
            self._adjacent.setdefault(r.from_concept, []).append(Hop(
                r.name, r.from_concept, r.to_concept, r.join.from_property, r.join.to_property, "out", many_forward))
            self._adjacent.setdefault(r.to_concept, []).append(Hop(
                r.name, r.to_concept, r.from_concept, r.join.to_property, r.join.from_property, "in", many_backward))

    # ------------------------------------------------------------------ paths
    def find_paths(self, start: str, end: str) -> list[JoinPath]:
        """Every shortest path from start to end over declared relationships (either direction)."""
        if start == end:
            return [JoinPath(start)]
        dist = {start: 0}
        queue = deque([start])
        while queue:
            current = queue.popleft()
            for hop in self._adjacent.get(current, []):
                if hop.to_concept not in dist:
                    dist[hop.to_concept] = dist[current] + 1
                    queue.append(hop.to_concept)
        if end not in dist:
            return []
        found: list[JoinPath] = []

        def walk(concept: str, hops: list[Hop]) -> None:
            if concept == end:
                found.append(JoinPath(start, tuple(hops)))
                return
            for hop in self._adjacent.get(concept, []):
                if dist.get(hop.to_concept) == dist[concept] + 1 and dist[hop.to_concept] <= dist[end]:
                    walk(hop.to_concept, hops + [hop])

        walk(start, [])
        return found

    def resolve_path(self, start: str, end: str, via=None) -> JoinPath:
        paths = self.find_paths(start, end)
        if not paths:
            raise PlanningError(f"No relationship path between {start} and {end}; they cannot be combined.")
        if via:
            names = [via] if isinstance(via, str) else list(via)
            canonical = []
            for name in names:
                if str(name).lower() not in self._relationship_names:
                    raise PlanningError(f"'via' names unknown relationship '{name}'. "
                                        f"Known: {sorted(self._relationship_names.values())}")
                canonical.append(self._relationship_names[str(name).lower()])
            chosen = [p for p in paths if p.relationships == canonical]
            if not chosen:
                raise PlanningError(f"No shortest path from {start} to {end} uses {canonical}. "
                                    f"Candidates: {'; '.join(p.describe() for p in paths)}.")
            paths = chosen
        if len(paths) > 1:
            raise PlanningError(f"Ambiguous: {len(paths)} equally short paths from {start} to {end}: "
                                f"{'; '.join(p.describe() for p in paths)}. Choose one with 'via', "
                                f"for example \"via\": {paths[0].relationships}.")
        return paths[0]

    # ------------------------------------------------------------- properties
    def resolve_property(self, ref, base_concept: str, role: str = "Filter") -> tuple[str, PropertyDefinition]:
        """Exact names and synonyms only. The execution path never guesses with fuzzy matching."""
        text = str(ref).strip()
        base = self.concepts[base_concept]
        for prop in base.properties:
            if prop.name == text:
                return base_concept, prop
        candidates = [canonical for kind, canonical in self.resolver.lookup.get(text.lower(), []) if kind == "property"]
        if len(candidates) > 1:
            raise PlanningError(f"{role} property '{ref}' is ambiguous: {sorted(candidates)}. "
                                f"Qualify it, for example '{sorted(candidates)[0]}'.")
        if candidates:
            concept, name = candidates[0].split(".", 1)
            return concept, next(p for p in self.concepts[concept].properties if p.name == name)
        if "." in text:  # "buyer.region": a concept synonym, then a property name or synonym
            left, right = text.split(".", 1)
            r = self.resolver.resolve(left, kinds=["concept"])
            if r["type"] == "concept" and r["match"] == "exact":
                for prop in self.concepts[r["canonical"]].properties:
                    if right.lower() in [prop.name.lower(), *[s.lower() for s in prop.synonyms]]:
                        return r["canonical"], prop
        raise PlanningError(f"{role} property '{ref}' is not defined on '{base_concept}' or on any other concept. "
                            f"Allowed on {base_concept}: {sorted(p.name for p in base.properties)}")

    # ------------------------------------------------------------------- plan
    def plan(self, metric_name: str, filters: list | None = None, group_by: list | None = None) -> QueryPlan:
        metric = next((m for m in self.ontology.metrics if m.name.lower() == str(metric_name).lower()), None)
        if metric is None:
            raise PlanningError(f"Unknown metric: {metric_name}")
        base = metric.concept
        plan = QueryPlan(metric=metric, base_concept=base)

        for item in filters or []:
            if not isinstance(item, dict):
                raise PlanningError("Each filter must be an object with property, operator and value.")
            concept, prop = self.resolve_property(item.get("property"), base, "Filter")
            operator = item.get("operator")
            if operator not in ALLOWED_OPERATORS:
                raise PlanningError(f"Unsupported filter operator: {operator}. Allowed: {sorted(ALLOWED_OPERATORS)}")
            try:
                placeholder, bound = prepare_value(prop.type, operator, item.get("value"))
            except ValueError as exc:
                raise PlanningError(str(exc)) from None
            path = self.resolve_path(base, concept, item.get("via"))
            plan.conditions.append(Condition(concept, prop.name, operator, item.get("value"), placeholder, bound, path))

        for item in group_by or []:
            spec = item if isinstance(item, dict) else {"property": item}
            concept, prop = self.resolve_property(spec.get("property"), base, "Group-by")
            path = self.resolve_path(base, concept, spec.get("via"))
            if not path.to_one:
                raise PlanningError(
                    f"Cannot group {metric.name} by {concept}.{prop.name}: {path.describe()} is one-to-many, so a "
                    f"{base} row would be counted in several groups and totals would be overstated. "
                    f"Use it as a filter, or group by a property of {base} or of a concept that each {base} "
                    f"row belongs to exactly one of.")
            plan.group_by.append(GroupKey(concept, prop.name, path))
        return plan
