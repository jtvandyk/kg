"""Step 2.2 — Entity linking: extract mentions → hybrid search → rerank → bind.

This is the most common silent failure point in NL→Cypher systems.
"Sarah's reports" must become WHERE p.id = 'sarah-chen-id', not a name string match.

Pipeline per mention:
  1. Extract proper-noun mentions with a cheap LLM call (structured output).
  2. Hybrid search (BM25 + vector) over the node-index.
  3. If top-1 score >= threshold → auto-resolve.
     Otherwise → surface disambiguation options to the caller.
"""
from __future__ import annotations
import json
import os
from dataclasses import dataclass, field
from azure.search.documents.models import VectorizedQuery
from clients import openai_client as oc, search_client as sc

EMBEDDING_DEPLOYMENT = os.environ.get("EMBEDDING_DEPLOYMENT", "text-embedding-3-large")
MINI_DEPLOYMENT = os.environ.get("MINI_DEPLOYMENT", "gpt-4o-mini")
DISAMBIG_THRESHOLD = float(os.environ.get("ENTITY_DISAMBIG_THRESHOLD", "0.7"))
CANDIDATES_PER_MENTION = int(os.environ.get("ENTITY_CANDIDATES", "5"))


@dataclass
class Candidate:
    node_id: str
    display_name: str
    node_type: str
    context_blurb: str
    score: float


@dataclass
class EntityMention:
    text: str
    likely_type: str
    resolved_id: str | None = None
    candidates: list[Candidate] = field(default_factory=list)
    needs_disambiguation: bool = False


@dataclass
class EntityLinkingResult:
    bindings: dict[str, str]            # mention text → node element_id
    mentions: list[EntityMention]
    needs_disambiguation: bool
    disambiguation_options: list[dict] = field(default_factory=list)


async def resolve(question: str, schema_text: str) -> EntityLinkingResult:
    mentions = await _extract_mentions(question, schema_text)
    if not mentions:
        return EntityLinkingResult(bindings={}, mentions=[], needs_disambiguation=False)

    resolved, unresolved = [], []
    for mention in mentions:
        candidates = await _hybrid_search(mention.text, mention.likely_type)
        mention.candidates = candidates
        if not candidates:
            resolved.append(mention)
            continue
        top = candidates[0]
        if top.score >= DISAMBIG_THRESHOLD:
            mention.resolved_id = top.node_id
            resolved.append(mention)
        else:
            mention.needs_disambiguation = True
            unresolved.append(mention)

    bindings = {m.text: m.resolved_id for m in resolved if m.resolved_id}
    disambiguation_options = [
        {
            "mention": m.text,
            "candidates": [
                {
                    "id": c.node_id,
                    "name": c.display_name,
                    "type": c.node_type,
                    "context": c.context_blurb,
                }
                for c in m.candidates
            ],
        }
        for m in unresolved
    ]
    return EntityLinkingResult(
        bindings=bindings,
        mentions=resolved + unresolved,
        needs_disambiguation=bool(unresolved),
        disambiguation_options=disambiguation_options,
    )


async def _extract_mentions(question: str, schema_text: str) -> list[EntityMention]:
    resp = await oc.mini().chat.completions.create(
        model=MINI_DEPLOYMENT,
        messages=[
            {
                "role": "system",
                "content": (
                    "Extract named entity mentions from the user question that refer to "
                    "specific nodes in a property graph. Only include proper nouns and "
                    "named entities — not general concepts or relationship types.\n"
                    "Output JSON: {\"mentions\": [{\"text\": str, \"likely_type\": str}]}\n\n"
                    f"Schema context (first 1000 chars):\n{schema_text[:1000]}"
                ),
            },
            {"role": "user", "content": question},
        ],
        response_format={"type": "json_object"},
        temperature=0,
    )
    data = json.loads(resp.choices[0].message.content)
    return [
        EntityMention(text=m["text"], likely_type=m.get("likely_type", ""))
        for m in data.get("mentions", [])
    ]


async def _hybrid_search(mention: str, node_type: str) -> list[Candidate]:
    vector = await _embed(mention)
    filter_expr = f"node_type eq '{node_type}'" if node_type else None
    results = await sc.node_client().search(
        search_text=mention,
        filter=filter_expr,
        vector_queries=[
            VectorizedQuery(
                vector=vector,
                k_nearest_neighbors=CANDIDATES_PER_MENTION,
                fields="embedding",
            )
        ],
        select=["node_id", "display_name", "node_type", "context_blurb"],
        top=CANDIDATES_PER_MENTION,
    )
    candidates = []
    async for doc in results:
        candidates.append(
            Candidate(
                node_id=doc["node_id"],
                display_name=doc["display_name"],
                node_type=doc.get("node_type", ""),
                context_blurb=doc.get("context_blurb", ""),
                score=doc.get("@search.score", 0.0),
            )
        )
    return candidates


async def _embed(text: str) -> list[float]:
    resp = await oc.frontier().embeddings.create(input=text, model=EMBEDDING_DEPLOYMENT)
    return resp.data[0].embedding
