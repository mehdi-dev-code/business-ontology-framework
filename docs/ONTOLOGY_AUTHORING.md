# Ontology authoring guide

Each ontology YAML contains:

- `ontology`, `version`
- `concepts`: business entities and their properties
- `relationships`: directed joins between concepts
- `metrics`: named aggregations
- `mappings`: CSV filename for each concept

## Rules the validator enforces

- Each concept has exactly one property marked `key: true`; property names are unique within a concept; `concept` is a reserved property name.
- Every property in the ontology must exist as a column in its mapped CSV.
- Join properties must have the same declared type.
- `SUM` and `AVG` need a numeric property. `COUNT` counts rows and needs no property.
- **A term (name or synonym) may belong to only one concept, relationship or metric.** If `buyer` is a synonym of `Customer`, no metric may also use `buyer`.
- Property names *may* repeat across concepts (`id`, `name`). Agents asking for a bare `id` get an `ambiguous` answer with the candidates; `Customer.id` and `customer id` are always unambiguous.

## Tips

- Use synonyms for the words business people actually say (`client`, `buyer`). Property synonyms work too (`territory` for `region`).
- Relationship `from` and `to` indicate traversal direction, not necessarily business ownership.
- `cardinality` is checked against the data when the graph is built (broken references and repeated values on the "one" side become warnings; `--strict` makes them errors).
- Foreign-key columns are read as text first, so identifiers such as `007` keep their zeros.
