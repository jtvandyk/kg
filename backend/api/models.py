from __future__ import annotations
from typing import Any
from pydantic import BaseModel


class QueryRequest(BaseModel):
    question: str
    tenant_id: str
    # Caller may supply pre-resolved entity bindings (e.g. after disambiguation UI)
    resolved_entities: dict[str, str] = {}


class NodeModel(BaseModel):
    id: str
    labels: list[str]
    properties: dict[str, Any]


class EdgeModel(BaseModel):
    id: str
    type: str
    start_node_id: str
    end_node_id: str
    properties: dict[str, Any]


class SubgraphModel(BaseModel):
    nodes: list[NodeModel]
    edges: list[EdgeModel]


class EntitySpan(BaseModel):
    entity_id: str
    start: int
    end: int


class SynthesisModel(BaseModel):
    summary: str
    entity_spans: list[EntitySpan]
    grounded: bool


class QueryResponse(BaseModel):
    status: str
    subgraph: SubgraphModel | None = None
    synthesis: SynthesisModel | None = None
    stats: dict[str, Any] = {}
    generated_cypher: str = ""
    retry_count: int = 0
    error_detail: str = ""
    disambiguation_options: list[dict[str, Any]] = []
