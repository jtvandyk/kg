"""Step 2.3 — Intent classification and Cypher generation.

Intent is classified first so we can retrieve intent-matched few-shot examples
before calling the expensive frontier model.  This keeps the prompt focused and
improves accuracy on the specific query class.
"""
from __future__ import annotations
import json
import os
from dataclasses import dataclass
from clients import openai_client as oc

FRONTIER_DEPLOYMENT = os.environ.get("FRONTIER_DEPLOYMENT", "gpt-4-1")
MINI_DEPLOYMENT = os.environ.get("MINI_DEPLOYMENT", "gpt-4o-mini")

INTENT_CLASSES = ["count", "path", "neighborhood", "aggregation", "filter", "comparison"]

# Extend this with your domain's real examples.  Treat as code — review changes.
FEW_SHOTS: dict[str, list[dict]] = {
    "count": [
        {
            "question": "How many people work in engineering?",
            "cypher": (
                "MATCH (p:Person)-[:WORKS_IN]->(d:Department {name: $dept})\n"
                "RETURN count(p) AS total\nLIMIT 1"
            ),
            "params": {"dept": "Engineering"},
        },
    ],
    "neighborhood": [
        {
            "question": "Show me Sarah Chen's direct reports",
            "cypher": (
                "MATCH (mgr:Person {id: $mgr_id})<-[:REPORTS_TO]-(r:Person)\n"
                "RETURN mgr, r\nLIMIT 50"
            ),
            "params": {"mgr_id": "<resolved>"},
        },
    ],
    "path": [
        {
            "question": "What is the shortest path between Alice and Bob?",
            "cypher": (
                "MATCH path = shortestPath(\n"
                "  (a:Person {id: $a_id})-[*..6]-(b:Person {id: $b_id})\n"
                ")\nRETURN path\nLIMIT 1"
            ),
            "params": {"a_id": "<resolved>", "b_id": "<resolved>"},
        },
    ],
    "aggregation": [
        {
            "question": "Which departments have the most employees?",
            "cypher": (
                "MATCH (p:Person)-[:WORKS_IN]->(d:Department)\n"
                "RETURN d.name AS department, count(p) AS headcount\n"
                "ORDER BY headcount DESC\nLIMIT 10"
            ),
            "params": {},
        },
    ],
    "filter": [
        {
            "question": "Find all projects started after 2023",
            "cypher": (
                "MATCH (proj:Project)\n"
                "WHERE proj.start_date > date($cutoff)\n"
                "RETURN proj\nLIMIT 100"
            ),
            "params": {"cutoff": "2023-01-01"},
        },
    ],
    "comparison": [
        {
            "question": "Compare headcount across regions",
            "cypher": (
                "MATCH (p:Person)-[:LOCATED_IN]->(r:Region)\n"
                "RETURN r.name AS region, count(p) AS headcount\n"
                "ORDER BY headcount DESC\nLIMIT 20"
            ),
            "params": {},
        },
    ],
}

SYSTEM_PROMPT = """\
You are an expert Neo4j Cypher generator for a read-only analytics platform.

Hard constraints:
- Always include LIMIT (max 500)
- Never use unlabeled MATCH — every node must have at least one label: MATCH (n:Label)
- Parameterize all literal values with $param_name
- Read-only queries only: no CREATE, MERGE, SET, DELETE, REMOVE, DETACH
- Avoid unintentional cartesian products (use WITH between separate MATCH chains)
- When the binding table provides resolved node IDs, use them in WHERE elementId(n) = $id

Output JSON exactly: {"cypher": str, "params": object, "rationale": str}
"""


@dataclass
class CypherResponse:
    cypher: str
    params: dict
    rationale: str
    intent: str


async def classify_intent(question: str) -> str:
    resp = await oc.mini().chat.completions.create(
        model=MINI_DEPLOYMENT,
        messages=[
            {
                "role": "system",
                "content": (
                    f"Classify the question into exactly one of: {', '.join(INTENT_CLASSES)}.\n"
                    "Output JSON: {\"intent\": str}"
                ),
            },
            {"role": "user", "content": question},
        ],
        response_format={"type": "json_object"},
        temperature=0,
    )
    data = json.loads(resp.choices[0].message.content)
    return data.get("intent", "neighborhood")


async def generate(
    question: str,
    schema_fragment: str,
    entity_bindings: dict[str, str],
    intent: str,
) -> CypherResponse:
    shots = FEW_SHOTS.get(intent, FEW_SHOTS["neighborhood"])
    shots_text = "\n\n".join(
        f"Q: {s['question']}\nCypher:\n{s['cypher']}\nParams: {json.dumps(s['params'])}"
        for s in shots
    )
    binding_text = (
        "\n".join(f"  {name!r} → elementId = {nid!r}" for name, nid in entity_bindings.items())
        if entity_bindings
        else "  (none — no named entities resolved)"
    )

    user_msg = (
        f"### Schema\n{schema_fragment}\n\n"
        f"### Resolved entities\n{binding_text}\n\n"
        f"### Examples ({intent})\n{shots_text}\n\n"
        f"### Question\n{question}"
    )

    resp = await oc.frontier().chat.completions.create(
        model=FRONTIER_DEPLOYMENT,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
    )
    data = json.loads(resp.choices[0].message.content)
    return CypherResponse(
        cypher=data["cypher"],
        params=data.get("params", {}),
        rationale=data.get("rationale", ""),
        intent=intent,
    )
