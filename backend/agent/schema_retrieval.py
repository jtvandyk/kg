"""Step 2.1 — Schema-aware retrieval from Azure AI Search.

The schema-descriptions index holds one document per node label and relationship
type.  Each document contains: label/type name, prose description, property
summary, and 1-3 example Cypher snippets.  We do hybrid (BM25 + vector) retrieval
and return a compact plain-text fragment, not raw JSON.
"""
from __future__ import annotations
import os
from dataclasses import dataclass, field
from azure.search.documents.models import VectorizedQuery
from clients import openai_client as oc, search_client as sc

EMBEDDING_DEPLOYMENT = os.environ.get("EMBEDDING_DEPLOYMENT", "text-embedding-3-large")
TOP_K = int(os.environ.get("SCHEMA_TOP_K", "8"))


@dataclass
class SchemaFragment:
    text: str
    raw_docs: list[dict] = field(default_factory=list)


async def fetch(question: str) -> SchemaFragment:
    vector = await _embed(question)
    results = await sc.schema_client().search(
        search_text=question,
        vector_queries=[
            VectorizedQuery(vector=vector, k_nearest_neighbors=TOP_K, fields="embedding")
        ],
        select=["label", "description", "properties_summary", "example_cypher"],
        top=TOP_K,
    )
    docs = [doc async for doc in results]
    return SchemaFragment(text=_format(docs), raw_docs=docs)


async def _embed(text: str) -> list[float]:
    resp = await oc.frontier().embeddings.create(input=text, model=EMBEDDING_DEPLOYMENT)
    return resp.data[0].embedding


def _format(docs: list[dict]) -> str:
    parts: list[str] = []
    for d in docs:
        parts.append(f"## {d.get('label', '?')}")
        parts.append(d.get("description", ""))
        if d.get("properties_summary"):
            parts.append(f"Properties: {d['properties_summary']}")
        if d.get("example_cypher"):
            parts.append(f"```cypher\n{d['example_cypher']}\n```")
        parts.append("")
    return "\n".join(parts)
