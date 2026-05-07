# Interim Strategy: Platform and Graph Converging in Parallel

The knowledge graph data is weeks away from completion. The platform (agent loop,
frontend, Azure topology) is built. This document captures what the team should do
in the gap so both hit production-ready at the same time.

---

## Core insight

The dependency is the **schema**, not the data. If node labels, relationship types,
and properties are agreed on now — even before nodes are loaded — almost everything
in the platform can be built, tested, and tuned in parallel with data engineering.

Real data should arrive into a working, already-validated system, not a blank one.

---

## 1. Lock the schema and generate a synthetic graph

**Who:** DE + DS together. One meeting, one output: a written schema (labels,
relationship types, property names, types, cardinalities).

**Then:** Write a script — Faker + neo4j Python driver — that generates 2–5k synthetic
nodes and relationships with realistic property distributions against that schema.
Seed it into a local or AuraDB Free Neo4j instance.

Every part of the pipeline can run against this graph immediately:
- Entity linking (do synthetic names resolve correctly?)
- Cypher generation and validation
- GDS stats (WCC, Louvain, degree distribution)
- Subgraph shaping and synthesis
- The full three-pane frontend

When real data arrives, it lands into a system that has already been exercised
end-to-end rather than one being debugged for the first time.

---

## 2. Build the eval set now — before any prompt tuning

**Who:** DS team. This is the highest-leverage thing they can do in the interim.

Write **50–100 triples** of the form:

```
(natural-language question, expected Cypher, expected node IDs)
```

Cover all six intent classes: `count`, `path`, `neighborhood`, `aggregation`,
`filter`, `comparison`. Cypher can be handwritten against the synthetic schema.

**Why this comes first:** Without an eval set, prompt tuning is guesswork. You will
not know whether NL→Cypher accuracy is improving or regressing, and you will not
know whether real-data accuracy is better or worse than synthetic-data accuracy.
The eval set also survives schema changes better than tuned prompts do.

Target: ~80% accuracy on the synthetic eval set before real data arrives. Re-run
the same eval set on real data in the first week after ingestion.

---

## 3. Populate the AI Search indexes against the locked schema

### `schema-descriptions` index

This index does **not** need loaded data — it needs prose. For each node label and
relationship type, write:

- A short description of what the label represents
- Property names, types, and example values
- 2–3 example Cypher snippets for common query patterns
- Example questions a user might ask that would involve this label

Have a human review each document before committing. Treat these as code: they live
in source control, they have reviewers, and stale descriptions cause silent retrieval
failures that are hard to debug.

Refresh process: run `CALL db.schema.visualization()` after real data loads, diff
against current docs, update and re-review any changed labels.

### `node-index` index

Seed from the synthetic graph now for entity-linking development. When real data
lands, run the embedding refresh worker to replace synthetic entries with real ones.
The index schema (fields: `node_id`, `display_name`, `node_type`, `context_blurb`,
`embedding`) does not change; only the documents change.

---

## 4. Frontend: build and harden against synthetic data

The three-pane layout, selection bus, disambiguation UI, error states, and URL
sharing are pure UI work with no dependency on real data.

Sequence:
1. Wire the three panes to a **hardcoded fixture JSON** (a static subgraph snapshot).
   Validate the selection bus, entity-span click-to-highlight, and map↔graph sync.
2. Swap to the **synthetic API** (agent loop running against synthetic Neo4j).
   Test disambiguation flow, error state rendering, and URL sharing.
3. Real data arrives; the frontend requires no changes.

Anything that feels rough or confusing against synthetic data will feel the same
against real data. Use this window to fix it.

---

## 5. Infrastructure and auth hardening

The Azure topology is defined in Bicep. Use the interim period to:

- Deploy the full topology to a `dev` environment and validate managed identity
  auth end-to-end (Container Apps → OpenAI, Container Apps → AI Search, Container
  Apps → Redis).
- Add the Key Vault secret references for Neo4j credentials to the Container App
  configuration (currently stubbed with comments in `container-apps.bicep`).
- Build the ACR image from `backend/Dockerfile`, push to your registry, and replace
  the placeholder image in the Bicep.
- Validate the tenant permission injection with synthetic tenants and known test
  cases. The regex approach in `validation.py` should be replaced with a proper
  Cypher AST rewriter before production if query patterns are complex.

---

## 6. GDS timing and budget

Run the GDS stat pipeline (WCC, Louvain, degree) against the synthetic graph at
various sizes (100 nodes, 500 nodes, 2k nodes) and measure wall time. The
architecture targets 200–500ms. If the synthetic graph shows GDS is slow, tune
the projection query or conditionally skip expensive algorithms before real data
arrives — it is easier to tune against a known graph than a live one under user
pressure.

---

## Convergence checklist

Before calling the platform production-ready on real data, confirm:

- [ ] Eval set passes ≥80% on real data (re-run the same triples)
- [ ] Entity linking resolves real names correctly (names and aliases differ from synthetic)
- [ ] Schema-description docs reviewed and updated after real data ingestion
- [ ] Node-index refreshed from real graph; embedding refresh worker runs on schedule
- [ ] Tenant permission injection tested with real tenant IDs
- [ ] GDS timing validated at real graph size; caching confirmed working
- [ ] End-to-end latency <5s measured from browser to subgraph rendered
- [ ] Cost ceiling set in Redis (per-tenant token budget)

---

## Key risk: entity linking on real names

Synthetic names will surface *different* entity-linking failure modes than real data.
Real names have aliases, abbreviations, misspellings, and co-occurrence patterns that
synthetic generation does not reproduce.

Budget **one sprint after real data lands** specifically for:
- Retuning the disambiguation threshold (`ENTITY_DISAMBIG_THRESHOLD`)
- Updating few-shot examples in `cypher_gen.py` with real question patterns
- Reviewing entity-linking failure cases from the eval set re-run

Do not assume synthetic-tuned prompts carry over cleanly. Everything else (frontend,
infrastructure, validation gates, GDS, synthesis grounding) should transfer without
rework.
