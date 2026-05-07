"""FastAPI application — single endpoint wrapping the agent loop.

Structured logging emits one JSON line per request with enough context to
reconstruct the full agent run in Log Analytics: question, generated Cypher,
retry count, per-stage latency, and final subgraph size.
"""
from __future__ import annotations
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from api.models import (
    EdgeModel,
    EntitySpan,
    NodeModel,
    QueryRequest,
    QueryResponse,
    SubgraphModel,
    SynthesisModel,
)
from agent.loop import AgentResult, run
from agent.subgraph_shaping import Subgraph
from agent.synthesis import SynthesisResult
from clients import neo4j_client as nc

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await nc.close_driver()


app = FastAPI(title="kg-agent-api", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # tighten to your Static Web App URL in production
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)


@app.post("/api/query", response_model=QueryResponse)
async def query(req: QueryRequest, request: Request) -> QueryResponse:
    t0 = time.monotonic()
    try:
        result: AgentResult = await run(req.question, req.tenant_id)
    except Exception as exc:
        log.exception("unhandled error in /api/query")
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    elapsed_ms = round((time.monotonic() - t0) * 1000)
    log.info(
        "query status=%s retries=%d nodes=%d edges=%d elapsed_ms=%d cypher=%r",
        result.status,
        result.retry_count,
        len(result.subgraph.nodes) if result.subgraph else 0,
        len(result.subgraph.edges) if result.subgraph else 0,
        elapsed_ms,
        result.generated_cypher[:120],
    )

    return QueryResponse(
        status=result.status,
        subgraph=_map_subgraph(result.subgraph),
        synthesis=_map_synthesis(result.synthesis),
        stats=result.stats,
        generated_cypher=result.generated_cypher,
        retry_count=result.retry_count,
        error_detail=result.error_detail,
        disambiguation_options=result.disambiguation_options,
    )


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


# ── Mapping helpers ────────────────────────────────────────────────────────────

def _map_subgraph(sg: Subgraph | None) -> SubgraphModel | None:
    if not sg:
        return None
    return SubgraphModel(
        nodes=[
            NodeModel(id=n.id, labels=n.labels, properties=n.properties)
            for n in sg.nodes
        ],
        edges=[
            EdgeModel(
                id=e.id,
                type=e.type,
                start_node_id=e.start_node_id,
                end_node_id=e.end_node_id,
                properties=e.properties,
            )
            for e in sg.edges
        ],
    )


def _map_synthesis(synth: SynthesisResult | None) -> SynthesisModel | None:
    if not synth:
        return None
    return SynthesisModel(
        summary=synth.summary,
        entity_spans=[EntitySpan(**s) for s in synth.entity_spans],
        grounded=synth.grounded,
    )
