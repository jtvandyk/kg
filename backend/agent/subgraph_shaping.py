"""Step 2.6 + Section 4.1/4.2 — Subgraph shaping and GDS statistics.

After the user's query runs, we expand each seed node one hop outward so the
visualization has structural context rather than a flat result table.

GDS stats are computed server-side, cached by subgraph content hash, and never
delegated to the LLM (it gets numbers wrong).
"""
from __future__ import annotations
import hashlib
import json
import os
from dataclasses import dataclass, field
from clients import neo4j_client as nc, redis_client as rc

SUBGRAPH_NODE_LIMIT = int(os.environ.get("SUBGRAPH_NODE_LIMIT", "500"))
GDS_CACHE_TTL = int(os.environ.get("GDS_CACHE_TTL_S", "3600"))


@dataclass
class Node:
    id: str
    labels: list[str]
    properties: dict


@dataclass
class Edge:
    id: str
    type: str
    start_node_id: str
    end_node_id: str
    properties: dict


@dataclass
class Subgraph:
    nodes: list[Node]
    edges: list[Edge]
    stats: dict = field(default_factory=dict)
    property_aggregates: dict = field(default_factory=dict)


# ── Subgraph shaping ──────────────────────────────────────────────────────────

_SHAPE_QUERY = """
UNWIND $seed_ids AS seed_id
MATCH (s) WHERE elementId(s) = seed_id AND s.__tenant_id = $tenant_id
OPTIONAL MATCH (s)-[r]-(nb)
WHERE nb.__tenant_id = $tenant_id
WITH
  collect(DISTINCT s)  AS seeds,
  collect(DISTINCT nb) AS neighbors,
  collect(DISTINCT r)  AS rels
RETURN seeds + neighbors AS all_nodes, rels AS all_rels
LIMIT $limit
"""


async def shape(records: list[dict], tenant_id: str) -> Subgraph:
    seed_ids = _extract_element_ids(records)
    if not seed_ids:
        return Subgraph(nodes=[], edges=[])

    driver = await nc.get_driver()
    async with driver.session() as session:
        result = await session.run(
            _SHAPE_QUERY,
            {"seed_ids": seed_ids, "tenant_id": tenant_id, "limit": SUBGRAPH_NODE_LIMIT},
        )
        record = await result.single()

    if not record:
        return Subgraph(nodes=[], edges=[])

    nodes = [_to_node(n) for n in record["all_nodes"] if n is not None]
    edges = [_to_edge(r) for r in record["all_rels"] if r is not None]
    return Subgraph(nodes=nodes, edges=edges)


def _extract_element_ids(records: list[dict]) -> list[str]:
    seen: dict[str, None] = {}
    for rec in records:
        for val in rec.values():
            if hasattr(val, "element_id"):
                seen[val.element_id] = None
    return list(seen)


def _to_node(n) -> Node:
    return Node(id=n.element_id, labels=list(n.labels), properties=dict(n))


def _to_edge(r) -> Edge:
    return Edge(
        id=r.element_id,
        type=r.type,
        start_node_id=r.start_node.element_id,
        end_node_id=r.end_node.element_id,
        properties=dict(r),
    )


# ── GDS statistics ─────────────────────────────────────────────────────────────

async def gds_stats(subgraph: Subgraph) -> dict:
    base = {
        "node_count": len(subgraph.nodes),
        "edge_count": len(subgraph.edges),
    }
    if len(subgraph.nodes) < 2:
        return base

    cache_key = f"gds:{_hash(subgraph)}"
    cached = await rc.get().get(cache_key)
    if cached:
        return json.loads(cached)

    stats = await _run_gds(subgraph)
    await rc.get().setex(cache_key, GDS_CACHE_TTL, json.dumps(stats))
    return stats


def _hash(subgraph: Subgraph) -> str:
    ids = sorted(n.id for n in subgraph.nodes) + sorted(e.id for e in subgraph.edges)
    return hashlib.sha256("|".join(ids).encode()).hexdigest()[:16]


async def _run_gds(subgraph: Subgraph) -> dict:
    node_ids = [n.id for n in subgraph.nodes]
    graph_name = f"req_{_hash(subgraph)}"
    stats: dict = {
        "node_count": len(subgraph.nodes),
        "edge_count": len(subgraph.edges),
    }

    driver = await nc.get_driver()
    async with driver.session() as session:
        try:
            # Project a named in-memory graph scoped to this request
            await session.run(
                "CALL gds.graph.project.cypher($name, "
                "'MATCH (n) WHERE elementId(n) IN $ids RETURN id(n) AS id', "
                "'MATCH (a)-[r]-(b) "
                " WHERE elementId(a) IN $ids AND elementId(b) IN $ids "
                " RETURN id(a) AS source, id(b) AS target', "
                "{parameters: {ids: $ids}})",
                {"name": graph_name, "ids": node_ids},
            )

            # Always: connected components
            cc = await (
                await session.run(
                    "CALL gds.wcc.stats($n) YIELD componentCount, componentDistribution "
                    "RETURN componentCount, componentDistribution",
                    {"n": graph_name},
                )
            ).single()
            if cc:
                stats["component_count"] = cc["componentCount"]
                dist = cc["componentDistribution"]
                stats["component_sizes"] = {
                    "min": dist.get("min"),
                    "max": dist.get("max"),
                    "p50": dist.get("p50"),
                }

            # Louvain for graphs with >20 nodes
            if len(subgraph.nodes) > 20:
                lv = await (
                    await session.run(
                        "CALL gds.louvain.stats($n) YIELD communityCount, modularity "
                        "RETURN communityCount, modularity",
                        {"n": graph_name},
                    )
                ).single()
                if lv:
                    stats["community_count"] = lv["communityCount"]
                    stats["modularity"] = round(lv["modularity"], 4)

            # Degree distribution — always useful for synthesis
            deg = await (
                await session.run(
                    "CALL gds.degree.stats($n) YIELD centralityDistribution "
                    "RETURN centralityDistribution",
                    {"n": graph_name},
                )
            ).single()
            if deg:
                d = deg["centralityDistribution"]
                stats["degree"] = {
                    "min": d.get("min"),
                    "max": d.get("max"),
                    "mean": round(d.get("mean", 0), 2),
                    "p50": d.get("p50"),
                    "p99": d.get("p99"),
                }

        finally:
            # Always drop the projection to free GDS memory
            try:
                await session.run("CALL gds.graph.drop($n)", {"n": graph_name})
            except Exception:
                pass

    return stats
