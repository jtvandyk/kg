"""Recreate the AI Search 'schema-descriptions' and 'node-index' from the fixture.

Reads:
  - backend/scripts/fixtures/vertices.jsonl  (one doc per graph node)
  - backend/schema/osint.py                  (one doc per label / edge type)

Both indexes are dropped and recreated to match the OSINT schema. Documents
are embedded with text-embedding-3-large via Azure OpenAI before upload.

Auth:
  - AI Search:    Managed Identity (Search Index Data Contributor)
  - Azure OpenAI: Managed Identity (Cognitive Services User)

Like load_to_gremlin.py, this script is **deferred** and requires WS-A
infrastructure. The schema docs themselves are derivable now via
`--dry-run` for validation.

CLI:
    python -m scripts.seed_search_indexes --dry-run
    python -m scripts.seed_search_indexes
    python -m scripts.seed_search_indexes --tenant tenant-alpha
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from schema.osint import EDGE_TYPES, VERTEX_LABELS, edge_description, label_description

DEFAULT_FIXTURES = Path(__file__).parent / "fixtures"

EMBED_DIM = int(os.environ.get("EMBED_DIM", "3072"))  # text-embedding-3-large default
EMBED_DEPLOYMENT = os.environ.get("EMBEDDING_DEPLOYMENT", "text-embedding-3-large")
SCHEMA_INDEX = os.environ.get("SCHEMA_INDEX_NAME", "schema-descriptions")
NODE_INDEX = os.environ.get("NODE_INDEX_NAME", "node-index")

REQUIRED_ENV = ("AI_SEARCH_ENDPOINT", "AZURE_OPENAI_ENDPOINT")


def schema_docs() -> list[dict]:
    """One doc per OSINT vertex label and edge type."""
    docs: list[dict] = []
    for label in VERTEX_LABELS:
        d = label_description(label)
        d["embed_text"] = (
            f"{d['label']}. {d['description']} Properties: {d['properties_summary']}"
        )
        docs.append(d)
    for edge in EDGE_TYPES:
        d = edge_description(edge)
        d["embed_text"] = (
            f"{d['label']} edge. {d['description']} Properties: {d['properties_summary']}"
        )
        docs.append(d)
    return docs


def node_docs(fixtures_dir: Path, tenant: str | None = None) -> list[dict]:
    """One doc per graph node — id + display name + aliases + tiny context blurb."""
    path = fixtures_dir / "vertices.jsonl"
    docs: list[dict] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            v = json.loads(line)
            if tenant and v["tenantId"] != tenant:
                continue
            display_name = v.get("name") or v.get("title") or v["id"]
            aliases = v.get("aliases") or []
            blurb = _blurb(v)
            docs.append(
                {
                    # Search doc keys cannot contain colons or other special chars
                    "doc_id": f"{v['tenantId']}_{v['id']}",
                    "node_id": v["id"],
                    "tenant_id": v["tenantId"],
                    "node_type": v["label"],
                    "display_name": display_name,
                    "aliases": aliases,
                    "context_blurb": blurb,
                    "embed_text": _embed_text(display_name, aliases, blurb),
                }
            )
    return docs


def _blurb(v: dict) -> str:
    label = v["label"]
    if label == "Person":
        return f"{v.get('role', '')} based in {v.get('country', '?')}".strip()
    if label == "Organization":
        return (
            f"{v.get('orgType', '')} organization in {v.get('country', '?')}, "
            f"founded {v.get('founded', '?')}"
        )
    if label == "Event":
        return (
            f"{v.get('eventType', '')} on {v.get('date', '?')} in "
            f"{v.get('country', '?')} (severity {v.get('severity', '?')})"
        )
    if label == "Location":
        return f"{v.get('locationType', '')} in {v.get('country', '?')}"
    if label == "Document":
        return f"{v.get('docType', '')} published {v.get('publishedAt', '?')}"
    return ""


def _embed_text(display_name: str, aliases: list[str], blurb: str) -> str:
    parts = [display_name]
    if aliases:
        parts.append("(also: " + ", ".join(aliases) + ")")
    if blurb:
        parts.append(blurb)
    return " — ".join(parts)


def _check_env() -> None:
    missing = [k for k in REQUIRED_ENV if not os.environ.get(k)]
    if missing:
        raise SystemExit(
            f"Missing required env vars: {', '.join(missing)}.\n"
            "Run after WS-A deploys AI Search + Azure OpenAI."
        )


def _build_schema_index_definition():
    from azure.search.documents.indexes.models import (
        HnswAlgorithmConfiguration,
        SearchableField,
        SearchField,
        SearchFieldDataType,
        SearchIndex,
        SimpleField,
        VectorSearch,
        VectorSearchProfile,
    )

    fields = [
        SimpleField(name="id", type=SearchFieldDataType.String, key=True),
        SimpleField(
            name="kind", type=SearchFieldDataType.String, filterable=True, facetable=True
        ),
        SearchableField(name="label", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="description", type=SearchFieldDataType.String),
        SearchableField(
            name="properties_summary", type=SearchFieldDataType.String
        ),
        SearchableField(name="example_query", type=SearchFieldDataType.String),
        SearchableField(name="example_cypher", type=SearchFieldDataType.String),
        SearchField(
            name="embedding",
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True,
            vector_search_dimensions=EMBED_DIM,
            vector_search_profile_name="default",
        ),
    ]
    vector_search = VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="default-hnsw")],
        profiles=[
            VectorSearchProfile(
                name="default", algorithm_configuration_name="default-hnsw"
            )
        ],
    )
    return SearchIndex(name=SCHEMA_INDEX, fields=fields, vector_search=vector_search)


def _build_node_index_definition():
    from azure.search.documents.indexes.models import (
        HnswAlgorithmConfiguration,
        SearchableField,
        SearchField,
        SearchFieldDataType,
        SearchIndex,
        SimpleField,
        VectorSearch,
        VectorSearchProfile,
    )

    fields = [
        SimpleField(name="doc_id", type=SearchFieldDataType.String, key=True),
        SimpleField(
            name="node_id", type=SearchFieldDataType.String, filterable=True
        ),
        SimpleField(
            name="tenant_id",
            type=SearchFieldDataType.String,
            filterable=True,
            facetable=True,
        ),
        SimpleField(
            name="node_type",
            type=SearchFieldDataType.String,
            filterable=True,
            facetable=True,
        ),
        SearchableField(name="display_name", type=SearchFieldDataType.String),
        SearchableField(
            name="aliases",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
        ),
        SearchableField(name="context_blurb", type=SearchFieldDataType.String),
        SearchField(
            name="embedding",
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True,
            vector_search_dimensions=EMBED_DIM,
            vector_search_profile_name="default",
        ),
    ]
    vector_search = VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="default-hnsw")],
        profiles=[
            VectorSearchProfile(
                name="default", algorithm_configuration_name="default-hnsw"
            )
        ],
    )
    return SearchIndex(name=NODE_INDEX, fields=fields, vector_search=vector_search)


def _embed_batch(client, texts: list[str]) -> list[list[float]]:
    resp = client.embeddings.create(input=texts, model=EMBED_DEPLOYMENT)
    return [d.embedding for d in resp.data]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument(
        "--tenant",
        default=None,
        help="If set, only seed node-index docs for this tenant (debugging).",
    )
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print doc previews and exit. Does not embed or upload.",
    )
    args = parser.parse_args(argv)

    schema = schema_docs()
    nodes = node_docs(args.fixtures, args.tenant)

    print(f"schema docs: {len(schema)}    node docs: {len(nodes)}")

    if args.dry_run:
        print("\n--- first schema doc ---")
        print(json.dumps(schema[0], indent=2))
        print("\n--- first node doc ---")
        print(json.dumps(nodes[0], indent=2))
        return 0

    _check_env()

    from azure.identity import ManagedIdentityCredential, get_bearer_token_provider
    from azure.search.documents import SearchClient
    from azure.search.documents.indexes import SearchIndexClient
    from openai import AzureOpenAI

    cred = ManagedIdentityCredential()
    endpoint = os.environ["AI_SEARCH_ENDPOINT"]

    idx_client = SearchIndexClient(endpoint=endpoint, credential=cred)

    # Recreate both indexes (drop + create).
    for name, defn in (
        (SCHEMA_INDEX, _build_schema_index_definition()),
        (NODE_INDEX, _build_node_index_definition()),
    ):
        try:
            idx_client.delete_index(name)
            print(f"deleted index: {name}")
        except Exception:
            pass
        idx_client.create_index(defn)
        print(f"created index: {name}")

    token_provider = get_bearer_token_provider(
        cred, "https://cognitiveservices.azure.com/.default"
    )
    aoai = AzureOpenAI(
        azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
        azure_ad_token_provider=token_provider,
        api_version="2024-10-21",
    )

    schema_client = SearchClient(
        endpoint=endpoint, index_name=SCHEMA_INDEX, credential=cred
    )
    node_client = SearchClient(
        endpoint=endpoint, index_name=NODE_INDEX, credential=cred
    )

    def _embed_and_upload(client, docs: list[dict], label: str) -> None:
        for i in range(0, len(docs), args.batch_size):
            batch = docs[i : i + args.batch_size]
            embeddings = _embed_batch(aoai, [d["embed_text"] for d in batch])
            for d, vec in zip(batch, embeddings):
                d["embedding"] = vec
                d.pop("embed_text", None)
            client.upload_documents(documents=batch)
            print(f"  {label}: uploaded {min(i + args.batch_size, len(docs))}/{len(docs)}")

    print("Embedding + uploading schema docs...")
    _embed_and_upload(schema_client, schema, SCHEMA_INDEX)
    print("Embedding + uploading node docs...")
    _embed_and_upload(node_client, nodes, NODE_INDEX)
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
