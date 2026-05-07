"""Step 2.5 — Self-correction: one retry with the error message in context.

A second failure returns a structured error rather than a third attempt.
Users prefer honest failure to slow failure.
"""
from __future__ import annotations
import json
import os
from clients import openai_client as oc

FRONTIER_DEPLOYMENT = os.environ.get("FRONTIER_DEPLOYMENT", "gpt-4-1")

SYSTEM_PROMPT = """\
You are an expert Neo4j Cypher generator. The previous attempt produced an error.
Analyse the error, fix the Cypher, and output JSON: {"cypher": str, "params": object, "rationale": str}.
Apply the same hard constraints as before: LIMIT required, no write clauses, no unlabeled MATCH.
"""


async def retry_cypher(
    question: str,
    schema_fragment: str,
    failed_cypher: str,
    error_message: str,
) -> dict:
    resp = await oc.frontier().chat.completions.create(
        model=FRONTIER_DEPLOYMENT,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Original question: {question}\n\n"
                    f"Schema:\n{schema_fragment}\n\n"
                    f"Failed Cypher:\n{failed_cypher}\n\n"
                    f"Error:\n{error_message}"
                ),
            },
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
    )
    return json.loads(resp.choices[0].message.content)
