"""Load the JSONL fixture into Azure Cosmos DB Gremlin API.

This script is **deferred** — it requires WS-A to be complete (Cosmos account
deployed, COSMOS_* env vars populated). The generator/validator work without
any Azure resources; this loader is the first piece that touches Cosmos.

Auth: account key (Key Vault secret reference in Container Apps) — see plan
WS-A. For local dev against the Cosmos emulator, point COSMOS_GREMLIN_ENDPOINT
to localhost and use the emulator key.

CLI:
    python -m scripts.load_to_gremlin                    # default fixture dir
    python -m scripts.load_to_gremlin --reset            # drop graph first
    python -m scripts.load_to_gremlin --batch-size 25
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

DEFAULT_DIR = Path(__file__).parent / "fixtures"

REQUIRED_ENV = (
    "COSMOS_GREMLIN_ENDPOINT",
    "COSMOS_DATABASE",
    "COSMOS_GRAPH",
    "COSMOS_KEY",
)


def _check_env() -> None:
    missing = [k for k in REQUIRED_ENV if not os.environ.get(k)]
    if missing:
        raise SystemExit(
            f"Missing required env vars: {', '.join(missing)}.\n"
            "Run after WS-A deploys Cosmos and exposes these to the runtime."
        )


def _load_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _vertex_query(v: dict) -> tuple[str, dict]:
    """Build a parameterized addV traversal for one vertex.

    Properties are written as separate .property() steps so we don't have to
    quote/escape values inline. Cosmos requires explicit id and partition-key
    properties on every vertex.
    """
    bindings: dict = {"vid": v["id"], "tid": v["tenantId"]}
    parts = [f"g.addV('{v['label']}').property('id', vid).property('tenantId', tid)"]
    for k, val in v.items():
        if k in ("label", "id", "tenantId"):
            continue
        param = f"p_{k}"
        bindings[param] = val
        parts.append(f".property('{k}', {param})")
    return "".join(parts), bindings


def _edge_query(e: dict) -> tuple[str, dict]:
    bindings: dict = {
        "fromId": e["fromId"],
        "toId": e["toId"],
        "tid": e["tenantId"],
    }
    parts = [
        "g.V().has('id', fromId).has('tenantId', tid)",
        f".addE('{e['label']}')",
        ".to(__.V().has('id', toId).has('tenantId', tid))",
    ]
    for k, val in e.get("properties", {}).items():
        param = f"p_{k}"
        bindings[param] = val
        parts.append(f".property('{k}', {param})")
    return "".join(parts), bindings


def _submit_with_retry(client, query: str, bindings: dict, max_attempts: int = 5):
    """Submit a Gremlin query with exponential backoff on Cosmos 429s.

    gremlinpython surfaces Cosmos throttling as GremlinServerError with
    status 429 in the message; we retry with backoff up to max_attempts.
    """
    delay = 0.5
    for attempt in range(1, max_attempts + 1):
        try:
            return client.submit(query, bindings).all().result()
        except Exception as exc:  # GremlinServerError lives in transport
            msg = str(exc)
            if "429" not in msg and "RequestRateTooLarge" not in msg:
                raise
            if attempt == max_attempts:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 8.0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop all vertices and edges before loading (destructive).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Render the first vertex/edge query and exit. Does not connect.",
    )
    args = parser.parse_args(argv)

    vertices = _load_jsonl(args.fixtures / "vertices.jsonl")
    edges = _load_jsonl(args.fixtures / "edges.jsonl")

    if args.dry_run:
        vq, vb = _vertex_query(vertices[0])
        eq, eb = _edge_query(edges[0])
        print("--- vertex sample ---")
        print(vq)
        print(json.dumps(vb, default=str, indent=2))
        print("--- edge sample ---")
        print(eq)
        print(json.dumps(eb, default=str, indent=2))
        return 0

    _check_env()

    # Defer the import so dry-run + generator + validator don't depend on
    # gremlinpython being installed.
    from gremlin_python.driver import client as gclient
    from gremlin_python.driver import serializer

    endpoint = os.environ["COSMOS_GREMLIN_ENDPOINT"]
    db = os.environ["COSMOS_DATABASE"]
    graph = os.environ["COSMOS_GRAPH"]
    key = os.environ["COSMOS_KEY"]
    url = f"wss://{endpoint}:443/"
    username = f"/dbs/{db}/colls/{graph}"

    client = gclient.Client(
        url,
        "g",
        username=username,
        password=key,
        message_serializer=serializer.GraphSONSerializersV2d0(),
    )

    try:
        if args.reset:
            print("Resetting graph (dropping all vertices)...")
            _submit_with_retry(client, "g.V().drop()", {})

        print(f"Loading {len(vertices)} vertices...")
        for i, v in enumerate(vertices, 1):
            q, b = _vertex_query(v)
            _submit_with_retry(client, q, b)
            if i % args.batch_size == 0:
                print(f"  vertices: {i}/{len(vertices)}")

        print(f"Loading {len(edges)} edges...")
        for i, e in enumerate(edges, 1):
            q, b = _edge_query(e)
            _submit_with_retry(client, q, b)
            if i % args.batch_size == 0:
                print(f"  edges: {i}/{len(edges)}")

        print("Done.")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
