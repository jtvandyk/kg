"""Step 4.2/4.3 — Property aggregation and LLM synthesis with grounding check.

Two-pass synthesis:
  1. Property aggregation: computed deterministically from the subgraph (not LLM).
  2. LLM synthesis: 1-2 paragraph natural-language summary grounded in the stats.
  3. Grounding check: verify entity_spans refer to real nodes and numbers are sane.
"""
from __future__ import annotations
import json
import re
import os
from collections import Counter
from dataclasses import dataclass
from clients import openai_client as oc
from agent.subgraph_shaping import Subgraph

MINI_DEPLOYMENT = os.environ.get("MINI_DEPLOYMENT", "gpt-4o-mini")
MAX_WORDS = int(os.environ.get("SYNTHESIS_MAX_WORDS", "150"))


@dataclass
class SynthesisResult:
    summary: str
    entity_spans: list[dict]    # [{entity_id, start, end}]
    grounded: bool


async def synthesize(
    question: str,
    subgraph: Subgraph,
    stats: dict,
    entity_bindings: dict[str, str],
) -> SynthesisResult:
    props = _aggregate_properties(subgraph)
    node_ids = {n.id for n in subgraph.nodes}

    prompt = (
        f"A user asked: {question!r}. "
        f"The subgraph contains {len(subgraph.nodes)} nodes and {len(subgraph.edges)} edges. "
        f"Network structure: {json.dumps(stats)}. "
        f"Property distributions: {json.dumps(props)}. "
        f"Resolved entities: {json.dumps(entity_bindings)}. "
        f"Write 1-2 paragraphs (max {MAX_WORDS} words). "
        "Lead with the direct answer. "
        "Mention structural features (communities, hubs, isolates) only if meaningful. "
        "Reference specific entities by name. "
        "Output JSON: "
        '{"summary": str, "entity_spans": [{"entity_id": str, "start": int, "end": int}]}'
    )

    resp = await oc.mini().chat.completions.create(
        model=MINI_DEPLOYMENT,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    data = json.loads(resp.choices[0].message.content)
    summary = data.get("summary", "")
    spans = data.get("entity_spans", [])

    return SynthesisResult(
        summary=summary,
        entity_spans=spans,
        grounded=_grounding_check(summary, spans, node_ids, stats),
    )


def _aggregate_properties(subgraph: Subgraph) -> dict:
    by_label: dict[str, list[dict]] = {}
    for node in subgraph.nodes:
        label = node.labels[0] if node.labels else "Unknown"
        by_label.setdefault(label, []).append(node.properties)

    result: dict = {}
    for label, nodes in by_label.items():
        agg: dict = {"count": len(nodes)}
        all_keys = {k for props in nodes for k in props}
        for key in all_keys:
            if key.startswith("__"):
                continue
            vals = [props[key] for props in nodes if key in props]
            if all(isinstance(v, (int, float)) for v in vals):
                agg[key] = {
                    "min": min(vals),
                    "max": max(vals),
                    "median": sorted(vals)[len(vals) // 2],
                }
            elif vals:
                top5 = Counter(str(v) for v in vals).most_common(5)
                agg[key] = {"top_values": top5}
        result[label] = agg

    # Per relationship type
    rel_counts: Counter = Counter()
    for edge in subgraph.edges:
        rel_counts[edge.type] += 1
    result["_relationships"] = dict(rel_counts)

    return result


def _grounding_check(
    summary: str,
    spans: list[dict],
    node_ids: set[str],
    stats: dict,
) -> bool:
    # Every entity_id in spans must exist in the subgraph
    for span in spans:
        if span.get("entity_id") not in node_ids:
            return False

    # Numbers in the summary must not grossly exceed actual graph size
    node_count = stats.get("node_count", 0)
    for n in (int(m) for m in re.findall(r"\b\d+\b", summary)):
        if n > max(node_count * 10, 1000):
            return False

    return True
