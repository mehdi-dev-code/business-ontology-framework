from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, AliasChoices

PropertyType = Literal["string", "integer", "number", "boolean", "date", "datetime"]

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

class PropertyDefinition(StrictModel):
    name: str
    type: PropertyType = "string"
    description: str = ""
    key: bool = False
    synonyms: list[str] = Field(default_factory=list)

class ConceptDefinition(StrictModel):
    name: str
    description: str = ""
    synonyms: list[str] = Field(default_factory=list)
    properties: list[PropertyDefinition] = Field(default_factory=list)

class JoinDefinition(StrictModel):
    from_property: str
    to_property: str

class RelationshipDefinition(StrictModel):
    name: str
    from_concept: str = Field(validation_alias=AliasChoices("from", "from_concept"))
    to_concept: str = Field(validation_alias=AliasChoices("to", "to_concept"))
    cardinality: Literal["one-to-one", "one-to-many", "many-to-one", "many-to-many"] = "many-to-many"
    description: str = ""
    synonyms: list[str] = Field(default_factory=list)
    join: JoinDefinition

class MetricDefinition(StrictModel):
    name: str
    concept: str
    aggregation: Literal["SUM", "AVG", "COUNT", "MIN", "MAX"]
    property: str | None = None
    description: str = ""
    synonyms: list[str] = Field(default_factory=list)

class MappingDefinition(StrictModel):
    source: str

class OntologyDefinition(StrictModel):
    ontology: str
    version: int = 1
    concepts: list[ConceptDefinition]
    relationships: list[RelationshipDefinition] = Field(default_factory=list)
    metrics: list[MetricDefinition] = Field(default_factory=list)
    mappings: dict[str, MappingDefinition] = Field(default_factory=dict)
