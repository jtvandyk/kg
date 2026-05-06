"""Azure AI Search clients for schema retrieval and node-entity lookup."""
from __future__ import annotations
import os
from azure.search.documents.aio import SearchClient
from azure.identity.aio import ManagedIdentityCredential

_schema: SearchClient | None = None
_nodes: SearchClient | None = None


def _cred() -> ManagedIdentityCredential:
    return ManagedIdentityCredential()


def schema_client() -> SearchClient:
    """Index: one doc per node label / relationship type with Cypher examples."""
    global _schema
    if _schema is None:
        _schema = SearchClient(
            endpoint=os.environ["AI_SEARCH_ENDPOINT"],
            index_name=os.environ.get("SCHEMA_INDEX_NAME", "schema-descriptions"),
            credential=_cred(),
        )
    return _schema


def node_client() -> SearchClient:
    """Index: one doc per graph node with display name, aliases, context blurb."""
    global _nodes
    if _nodes is None:
        _nodes = SearchClient(
            endpoint=os.environ["AI_SEARCH_ENDPOINT"],
            index_name=os.environ.get("NODE_INDEX_NAME", "node-index"),
            credential=_cred(),
        )
    return _nodes
