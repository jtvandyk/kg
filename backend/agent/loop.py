"""Main agent loop — orchestrates all pipeline steps.

Execution order (mirrors §2 of the architecture doc):
  1. Schema-aware retrieval (2.1)
  2. Entity linking with disambiguation gate (2.2)
  3. Intent classification (2.3)
  4. Cypher generation (2.3)
  5. Validation gates + permission injection (2.4)
  6. Execute; on failure → one self-correction retry (2.5)
  7. Subgraph shaping (2.6)
  8. GDS stats (§4.1)
  9. LLM synthesis with grounding check (§4.3)
"""
from __future__ import annotations
import logging
from dataclasses import dataclass, field

from agent import (
    schema_retrieval,
    entity_linking,
    cypher_gen,
    validation,
    self_correction,
    subgraph_shaping,
    synthesis,
)
from agent.cypher_gen import CypherResponse
from agent.subgraph_shaping import Subgraph
from agent.synthesis import SynthesisResult
from agent.validation import ValidationError

log = logging.getLogger(__name__)


@dataclass
class AgentResult:
    status: str                           # ok | disambiguation_needed | cypher_failed | error
    subgraph: Subgraph | None = None
    synthesis: SynthesisResult | None = None
    stats: dict = field(default_factory=dict)
    generated_cypher: str = ""
    retry_count: int = 0
    error_detail: str = ""
    disambiguation_options: list[dict] = field(default_factory=list)


async def run(question: str, tenant_id: str) -> AgentResult:
    # ── Step 1: schema retrieval ───────────────────────────────────────────────
    schema = await schema_retrieval.fetch(question)
    log.debug("schema fragment: %d chars", len(schema.text))

    # ── Step 2: entity linking ─────────────────────────────────────────────────
    entity_result = await entity_linking.resolve(question, schema.text)
    if entity_result.needs_disambiguation:
        log.info("disambiguation needed for %d mention(s)", len(entity_result.disambiguation_options))
        return AgentResult(
            status="disambiguation_needed",
            disambiguation_options=entity_result.disambiguation_options,
        )

    # ── Step 3: intent ─────────────────────────────────────────────────────────
    intent = await cypher_gen.classify_intent(question)
    log.debug("intent: %s", intent)

    # ── Step 4: Cypher generation ──────────────────────────────────────────────
    cypher_resp: CypherResponse = await cypher_gen.generate(
        question, schema.text, entity_result.bindings, intent
    )
    log.debug("generated cypher:\n%s", cypher_resp.cypher)

    # ── Steps 5 & 6: validate + execute with one self-correction retry ─────────
    records: list[dict] = []
    retry_count = 0
    last_error = ""

    for attempt in range(2):
        try:
            validated = await validation.validate_and_inject(cypher_resp, tenant_id)
            records = await validation.execute(validated)
            break
        except (ValidationError, Exception) as exc:
            last_error = str(exc)
            stage = exc.stage if isinstance(exc, ValidationError) else "execution"
            log.warning("attempt %d failed [%s]: %s", attempt, stage, last_error)

            if attempt == 0:
                retry_count = 1
                corrected = await self_correction.retry_cypher(
                    question, schema.text, cypher_resp.cypher, last_error
                )
                cypher_resp = CypherResponse(
                    cypher=corrected["cypher"],
                    params=corrected.get("params", {}),
                    rationale=corrected.get("rationale", ""),
                    intent=intent,
                )
                log.debug("corrected cypher:\n%s", cypher_resp.cypher)
            else:
                # Second failure — return structured error, don't attempt a third time
                return AgentResult(
                    status="cypher_failed",
                    generated_cypher=cypher_resp.cypher,
                    retry_count=retry_count,
                    error_detail=(
                        f"I couldn't translate this query.\n"
                        f"Last Cypher attempt:\n{cypher_resp.cypher}\n\n"
                        f"Error: {last_error}"
                    ),
                )

    # ── Step 7: subgraph shaping ───────────────────────────────────────────────
    subgraph = await subgraph_shaping.shape(records, tenant_id)
    log.info(
        "subgraph: %d nodes, %d edges",
        len(subgraph.nodes),
        len(subgraph.edges),
    )

    # ── Step 8: GDS stats ──────────────────────────────────────────────────────
    stats = await subgraph_shaping.gds_stats(subgraph)

    # ── Step 9: synthesis ──────────────────────────────────────────────────────
    synth = await synthesis.synthesize(question, subgraph, stats, entity_result.bindings)

    return AgentResult(
        status="ok",
        subgraph=subgraph,
        synthesis=synth,
        stats=stats,
        generated_cypher=cypher_resp.cypher,
        retry_count=retry_count,
    )
