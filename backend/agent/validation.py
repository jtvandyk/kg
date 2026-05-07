"""Step 2.4 — Validation gates and permission injection.

Gates (in order):
  1. Write-clause inspection — hard reject.
  2. Unlabeled MATCH detection — hard reject.
  3. LIMIT presence — auto-append if missing.
  4. Permission injection — add tenant WHERE clause.
     NOTE: The regex approach here handles common single-scope queries.
     Production deployments should replace _inject_tenant with a proper
     Cypher AST rewriter (e.g. py2neo's CypherLexer or a custom visitor
     over neo4j-driver's internal parser).
  5. Syntax check via EXPLAIN against Neo4j — catches schema errors for free.
  6. Execution with timeout and row cap.
"""
from __future__ import annotations
import re
import os
from dataclasses import dataclass
from neo4j.exceptions import CypherSyntaxError, ClientError
from clients import neo4j_client as nc
from agent.cypher_gen import CypherResponse

WRITE_RE = re.compile(
    r"\b(CREATE|MERGE|SET|DELETE|REMOVE|DETACH\s+DELETE|CALL\s+apoc\.\w*write)\b",
    re.IGNORECASE,
)
UNLABELED_MATCH_RE = re.compile(r"MATCH\s*\(\s*\w*\s*\)(?!\s*:)", re.IGNORECASE)
LIMIT_RE = re.compile(r"\bLIMIT\b", re.IGNORECASE)
WHERE_RE = re.compile(r"\bWHERE\b", re.IGNORECASE)
RETURN_RE = re.compile(r"\bRETURN\b", re.IGNORECASE)

QUERY_TIMEOUT = float(os.environ.get("QUERY_TIMEOUT_MS", "8000")) / 1000
ROW_LIMIT = int(os.environ.get("QUERY_ROW_LIMIT", "500"))


@dataclass
class ValidatedQuery:
    cypher: str
    params: dict
    rationale: str


class ValidationError(Exception):
    def __init__(self, stage: str, detail: str) -> None:
        self.stage = stage
        self.detail = detail
        super().__init__(f"[{stage}] {detail}")


async def validate_and_inject(cypher_resp: CypherResponse, tenant_id: str) -> ValidatedQuery:
    cypher = cypher_resp.cypher.strip().rstrip(";")
    params = dict(cypher_resp.params)

    # Gate 1: no write clauses
    if WRITE_RE.search(cypher):
        raise ValidationError("write_clause", "Query contains write operations")

    # Gate 2: every MATCH must carry a label
    if UNLABELED_MATCH_RE.search(cypher):
        raise ValidationError("unlabeled_match", "MATCH without a node label detected")

    # Gate 3: enforce LIMIT
    if not LIMIT_RE.search(cypher):
        cypher = f"{cypher}\nLIMIT {ROW_LIMIT}"

    # Gate 4: inject tenant/ACL filter — never trust the LLM to include this
    cypher, params = _inject_tenant(cypher, tenant_id, params)

    # Gate 5: syntax check (free — Neo4j parses without executing)
    await _explain(cypher, params)

    return ValidatedQuery(cypher=cypher, params=params, rationale=cypher_resp.rationale)


def _inject_tenant(cypher: str, tenant_id: str, params: dict) -> tuple[str, dict]:
    """Inject a tenant constraint into the query.

    Strategy: append `n.__tenant_id = $__tenant_id` to the first WHERE clause,
    or insert a WHERE clause immediately before RETURN if none exists.
    This covers the common single-scope MATCH-RETURN pattern.

    For queries with multiple WITH-scoped MATCH chains, a full AST rewrite is
    required — replace this function with one based on a proper Cypher parser.
    """
    params = dict(params)
    params["__tenant_id"] = tenant_id
    tenant_cond = "n.__tenant_id = $__tenant_id"

    if WHERE_RE.search(cypher):
        # Append to the last WHERE clause before RETURN
        # Regex: find WHERE ... RETURN and insert AND <cond> before RETURN
        cypher = re.sub(
            r"(\bWHERE\b)(.*?)(\bRETURN\b)",
            lambda m: m.group(1) + m.group(2) + f"  AND {tenant_cond}\n" + m.group(3),
            cypher,
            count=1,
            flags=re.IGNORECASE | re.DOTALL,
        )
    else:
        cypher = RETURN_RE.sub(
            f"WHERE {tenant_cond}\nRETURN",
            cypher,
            count=1,
        )

    return cypher, params


async def _explain(cypher: str, params: dict) -> None:
    driver = await nc.get_driver()
    async with driver.session() as session:
        try:
            await session.run(f"EXPLAIN {cypher}", params)
        except (CypherSyntaxError, ClientError) as exc:
            raise ValidationError("cypher_syntax", str(exc)) from exc


async def execute(validated: ValidatedQuery) -> list[dict]:
    driver = await nc.get_driver()
    async with driver.session() as session:
        result = await session.run(
            validated.cypher,
            validated.params,
            timeout=QUERY_TIMEOUT,
        )
        records = await result.data()
    return records[:ROW_LIMIT]
