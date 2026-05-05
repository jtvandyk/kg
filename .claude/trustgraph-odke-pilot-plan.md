# Pilot Plan — Hybrid TrustGraph/ODKE+ News-Article Triple Extraction on Azure

## Context

This pilot builds a one-person, one-month working pipeline that ingests BBC Monitoring news articles, extracts ontology-grounded RDF triples using a hybrid TrustGraph/ODKE+ approach (per the supplied addendum, Parts A–H), and lands them in Neo4j Aura via the `neosemantics` (n10s) plugin. The intended outcome is a measurable, reproducible extraction loop with a frozen gold-set baseline by end of month, suitable as a foundation for any downstream KG-driven analytics.

The existing `az-ml-experiments` repo (instability forecasting on Azure ML + ADLS Gen2 + Key Vault + MLflow) provides operational patterns to mirror — managed identity, Key Vault for credentials, ADLS-as-source-of-truth, notebook-stage decomposition — but **no code is directly reused**. The triple-extraction pipeline is a parallel project in a new Foundry workspace, sharing the existing ADLS account.

Three decisions fixed by the user upfront:
- **Source:** BBC Monitoring (institutional subscription; rich metadata incl. source language, original publication, country, themes).
- **Ontology scope:** general-purpose, open-domain — no prior reuse of ACLED/V-Dem domain artifacts. Feng et al. CQ-driven discovery aligned to Wikidata.
- **Dev home:** new Microsoft Foundry project. Existing AML workspace is undisturbed.

## Architecture (sized for pilot)

```
STORAGE       — Azure Data Lake Storage Gen2 (existing account, new container or path prefix)
                raw/{date}/                : BBC Monitoring articles (JSON + extracted text)
                chunks/{doc_id}.parquet    : chunked text + metadata
                ontology/v{N}.ttl          : versioned OWL/Turtle ontology
                slices/{entity_type}.json  : pre-computed compact ontology slices (Format-3)
                triples/{doc_id}.ttl       : extracted triples in Turtle with PROV-O lineage
                audit/gold/v{N}/           : frozen gold-set artifacts (chunks, triples, guidelines)
                audit/runs/{date}/         : per-run eval metrics, sampled triples, error logs

COMPUTE/LLM   — Microsoft Foundry project (new)
                Notebooks                  : interactive dev (Notebooks 00–04 below)
                Model deployments          : GPT-4.1 (extractor, anchor),
                                             GPT-4.1-mini (grounder, HyDE, type classifier, refiner),
                                             text-embedding-3-large (embeddings)
                Prompt Flow                : DEFERRED to month 2 (Notebook 05)
                Evaluation Service         : groundedness + custom OC/Faithfulness graders
                Application Insights       : end-to-end traces, prompt-level cost/latency

RETRIEVAL     — Azure AI Search (S1 with semantic ranker)
                ontology-predicates index  : 2 vector fields (description_vector, usage_phrases_vector),
                                             domain/range filters, frequency, slice_serialization
                ontology-classes index     : OWL classes with parents/children
                document-chunks index      : 1 vector field, extraction_status filter, type filter
                Integrated vectorizer      : managed-identity call to embeddings deployment

GRAPH         — Neo4j Aura Professional (smallest tier, Azure Marketplace)
                Plugins: APOC + neosemantics (n10s)
                graphconfig: handleVocabUris=SHORTEN, handleMultival=ARRAY, handleRDFTypes=LABELS
                Ingest path: n10s.rdf.import.fetch from ADLS SAS URL → Turtle → labeled property graph
                Reification: n10s RDF-star mode for confidence/provenance on edges

GOVERNANCE    — Azure Key Vault     (BBC Monitoring creds, Aura URI/password, model endpoint keys)
                Microsoft Entra ID  (managed identity for service-to-service)
                GitHub              (this repo, branch claude/azure-trustgraph-odke-architecture-5FWxa)
                Application Insights (Foundry-native traces; replaces MLflow for LLM-loop observability)
```

Five Azure services + governance. No Spark cluster. No self-hosted triple store. No Synapse.
**Approximate monthly run-rate at pilot scale:** low thousands USD, dominated by GPT-4-class extractor calls.

## Repository layout for new code

New top-level path in this repo (parallel to existing `notebooks/01_data_pull` etc.):

```
notebooks/05_triple_extraction/
├── 00_ingest_bbc_monitoring.ipynb     # Pull a date range to raw/, dedupe
├── 01_ontology_building.ipynb         # Feng et al. CQ pipeline → ontology/v{N}.ttl
├── 02_ontology_slicing.ipynb          # Per-entity-type compact slices → slices/
├── 03_extraction_dev.ipynb            # Six-phase composite (D.8); iterative LLM loop
├── 04_evaluation.ipynb                # OC, Faithfulness, F1 vs gold; logs to App Insights
└── prompts/                           # Versioned prompt templates (anchor, extractor, grounder, refiner, HyDE)

src/triple_extraction/
├── ingest_bbc.py                      # BBC Monitoring fetch + parse helpers
├── ontology_io.py                     # Turtle ↔ JSON, AI Search push, n10s import helpers
├── ai_search.py                       # Multi-view hybrid retrieval (D.2): surface + HyDE + type-filtered
├── slicing.py                         # Compact Format-3 serialization (D.5); hierarchical expansion (D.4)
├── extraction.py                      # Six-phase composite per chunk (D.8)
├── eval_harness.py                    # Strict/lenient F1, OC, Faithfulness, negative-space checks
└── prov.py                            # PROV-O Turtle generation: chunk hash, model hash, slice version

audit/gold/v1.0/
├── guidelines.md                      # Frozen annotation guidelines (Phase 1 of H.2)
├── chunks/chunk_*.json                # Anchor-first JSONs (schema in H.3)
├── gold_triples.ttl                   # n10s-loadable
└── gold_triples.json                  # Eval-harness-loadable
```

## The five-notebook decomposition (per addendum Part G.3)

**Notebook 00 — `00_ingest_bbc_monitoring.ipynb`** (NEW; not in addendum, specific to BBC Monitoring)
- Read BBC Monitoring credentials from Key Vault.
- Fetch articles by date range; persist raw JSON + extracted plain text to `raw/{date}/`.
- Capture per-article provenance: source URL, source publication, source country, source language, original publication date, ingestion timestamp, content hash.
- Dedupe by content hash; track in a small Delta-style manifest at `raw/_manifest.parquet`.
- Pilot target: 500–2,000 articles spanning ~30 days.

**Notebook 01 — `01_ontology_building.ipynb`** (Part B.3 stages 1–6)
- Sample 100–200 articles from `raw/`.
- Stage 1 — CQ generation per Feng et al. prompt (Part B.2.1).
- Stage 1 — Predicate extraction from CQs (Part B.2.2).
- Stage 2 — Wikidata alignment: pre-filter ~3,000 properties (item, quantity, string, monolingual text, time); vector-search; LLM-as-judge confirmation (Part B.2.3).
- Stage 3 — Embedding cluster + merge for unmatched candidates; LLM-as-judge for pairwise equivalence.
- Stage 4 — Frequency + coverage filtering.
- Stage 5 — Pilot OC/Faithfulness on 50 held-out chunks.
- Stage 6 — OWL/Turtle output (Part B.2.4 prompt) → `ontology/v1.ttl`. Sizing target: 50–200 predicates.
- Push to AI Search `ontology-predicates` and `ontology-classes` indices.

**Notebook 02 — `02_ontology_slicing.ipynb`** (Part D.6 / ODKE+ Phase 0)
- For each entity type T in the ontology: compact Format-3 slice with predicate, description, domain, range, qualifiers, normalization config (Part D.5).
- Hierarchical expansion: include parents/children/inverses (Part D.4).
- Budget: 300 tokens per type slice.
- Persist `slices/{entity_type}.json`. Cadence: weekly, after any ontology refresh.

**Notebook 03 — `03_extraction_dev.ipynb`** (Part D.8 six-phase composite)
- Phase 1 (per chunk) — type detection (small-model agent).
- Phase 2 — multi-view ontology slice retrieval against AI Search (Part F.2 query pattern):
  - View 1: surface-text hybrid query
  - View 2: HyDE-expanded query (small-model-generated hypothetical predicate descriptions)
  - View 3: entity-type-filtered query
  - Union, rank by view-agreement, compress to ~600 tokens
- Phase 3 — open extraction (capable model, structured JSON output, anchor-grounded; Part A.6 + A.7 composite).
- Phase 4 — per-triple targeted refinement (small model with type-filtered candidate slice; Wikontic Stage 2 pattern from D.3).
- Phase 5 — grounder verification (Part A.5 binary True/False prompt).
- Phase 6 — persist accepted triples as Turtle to `triples/{doc_id}.ttl` with PROV-O lineage; promote chunk to AI Search `document-chunks` index with `extraction_status='validated'`.
- Load to Neo4j Aura via `n10s.rdf.import.fetch(<adls_sas_url>, 'Turtle')`.

**Notebook 04 — `04_evaluation.ipynb`** (Part H.7)
- Strict and lenient F1 against frozen gold set.
- Predicate-only F1 (isolates ontology-grounding quality).
- Anchor recall, span IoU, type accuracy.
- **Negative-space violations** (hallucination check via gold's explicit `negative_space` entries).
- **OC** (Ontology Conformance) and **Faithfulness** (Wesslund et al.) per Part B.2 P6.
- All metrics logged to Application Insights as custom events.

## Gold-set construction (per Part H, the 3-day protocol)

This is the highest-leverage Week 4 deliverable — it's what makes every prompt change measurable thereafter.

- **Phase 1:** Scope definition document → becomes `audit/gold/v1.0/guidelines.md`. Entity types in/out, predicates in/out (top 30–50 from `ontology/v1.ttl`), unit of annotation (sentence-level), rules for implicit/hedged/negated triples.
- **Phase 2:** Stratified sample of 40–60 chunks from 15–25 articles. 60% predicate-rich, 25% edge cases, 15% negative-space.
- **Phase 3:** Pilot annotation, two passes 24h apart, target intra-annotator F1 ≥0.85.
- **Phase 4:** Full annotation (35–55 chunks), 2-hour blocks with breaks; questions log; periodic guideline refresh.
- **Phase 5:** Adjudication (consistency, span, type checks). Freeze as `gold_v1.0`. Export `gold_triples.ttl` (n10s) and `gold_triples.json` (eval harness).
- Tooling: **Doccano** in Docker locally + 30-line Python exporter to the H.3 anchor-first JSON schema.
- **Do not pre-label with the LLM** — keeps the gold set independent of the pipeline (per Part H.4 / Schroeder et al. automation-bias evidence).

## One-month timeline

**Week 1 — Foundation**
- Day 1: Provision new Foundry project; deploy GPT-4.1, GPT-4.1-mini, text-embedding-3-large. Provision AI Search S1 (semantic ranker enabled). Provision Neo4j Aura Professional (smallest tier) via Azure Marketplace; install APOC + n10s; run `n10s.graphconfig.init`.
- Day 2: Key Vault entries (BBC Monitoring creds, Aura URI/password). Grant Foundry managed identity Storage Blob Data Contributor on the existing ADLS account. Wire integrated vectorizer (AI Search → embeddings deployment) under managed identity. Connectivity smoke tests from a Foundry notebook to all four services.
- Days 3–5: Build `src/triple_extraction/ingest_bbc.py` and Notebook 00. Pull 500–2,000 articles to `raw/`. Dedupe; verify metadata capture; build the manifest.

**Week 2 — Ontology**
- Days 6–8: Notebook 01 (ontology building). Iterate until OWL/Turtle output has 50–200 predicates with credible Wikidata alignment for the majority.
- Day 9: Push ontology to AI Search `ontology-predicates` + `ontology-classes` indices via push API. Validate with sample multi-view queries.
- Day 10: Notebook 02 (per-type slicing pre-cache). Manually inspect 5 slice outputs.

**Week 3 — Extraction**
- Days 11–13: Notebook 03 — six-phase composite end-to-end on one chunk, then 10 chunks, then 50. Iterate prompts (`prompts/anchor.md`, `prompts/extractor.md`, `prompts/grounder.md`, `prompts/refiner.md`, `prompts/hyde.md`). Tune until structured outputs are stable.
- Day 14: Hook Turtle output to Neo4j Aura via `n10s.rdf.import.fetch`. Verify round-trip and `:Statement` reification.
- Day 15: First useful Cypher queries. Smoke-test the per-run audit sampling pipeline.

**Week 4 — Gold set + Eval + Scale-out**
- Days 16–18: Gold-set 3-day protocol. Freeze `gold_v1.0`.
- Day 19: Notebook 04 (eval harness). Run baseline metrics. Log to Application Insights.
- Day 20: Run Notebook 03 over the full ingested corpus. Load to Neo4j. Capture first measured precision/recall/OC/Faithfulness numbers. Write a one-page result memo.

**Deferred to month 2+**
- Notebook 05 / Foundry Prompt Flow DAG productionization
- Azure Functions timer-trigger for scheduled nightly extraction
- Power BI audit dashboard fed from Aura via Cypher + ADLS mirror
- Streaming ingestion from BBC Monitoring (vs. batch date-range pulls)
- Multiple-environment split (dev/staging/prod)

## Critical files to be created (with cross-references)

| Path | Purpose | Anchored in addendum |
|---|---|---|
| `notebooks/05_triple_extraction/00_ingest_bbc_monitoring.ipynb` | BBC Monitoring fetch loop | new for this pilot |
| `notebooks/05_triple_extraction/01_ontology_building.ipynb` | CQ-driven Wikidata-aligned ontology discovery | Part B.3, B.2.1–B.2.4 |
| `notebooks/05_triple_extraction/02_ontology_slicing.ipynb` | Per-entity-type compact slice pre-cache | Part D.5, D.6 |
| `notebooks/05_triple_extraction/03_extraction_dev.ipynb` | Six-phase composite extraction | Part D.8, A.4–A.7 |
| `notebooks/05_triple_extraction/04_evaluation.ipynb` | F1/OC/Faithfulness eval harness | Part B.2 P6, H.7 |
| `src/triple_extraction/ai_search.py` | Multi-view hybrid retrieval | Part D.2, F.2 |
| `src/triple_extraction/slicing.py` | Format-3 serialization + hierarchical expansion | Part D.4, D.5 |
| `src/triple_extraction/extraction.py` | Per-chunk six-phase orchestration | Part D.8 |
| `src/triple_extraction/eval_harness.py` | Triple-level + element-level + hallucination metrics | Part H.7 |
| `src/triple_extraction/prov.py` | PROV-O Turtle templates | TrustGraph PROV-O pattern |
| `audit/gold/v1.0/guidelines.md` | Frozen annotation guidelines | Part H.2, H.3 |
| `audit/gold/v1.0/gold_triples.{ttl,json}` | The frozen baseline | Part H.3, H.7 |
| `prompts/{anchor,extractor,grounder,refiner,hyde}.md` | Versioned prompt templates | Part A.4–A.7, D.1 |

## Patterns to mirror from the existing repo (no direct reuse)

- **Key Vault for credentials** — same pattern as `utils/keyvault.py` for ACLED/GCP creds; new entries for BBC Monitoring + Aura.
- **ADLS-as-source-of-truth** — every notebook reads/writes to ADLS only; no local state between notebooks.
- **Managed identity via `DefaultAzureCredential`** — Foundry compute gets the same RBAC pattern AML compute already uses.
- **Stage-decomposed notebooks** — each notebook is independently runnable and writes a stable artifact downstream notebooks consume.

## Verification

End-to-end success criteria for end of month 1:
1. **Ingest:** ≥500 BBC Monitoring articles in `raw/`, content-hash deduped, with full provenance metadata.
2. **Ontology:** `ontology/v1.ttl` with 50–200 predicates, ≥60% Wikidata-aligned, indexed and queryable in AI Search.
3. **Extraction:** Notebook 03 runs end-to-end on the full corpus without manual intervention; outputs valid Turtle in `triples/`.
4. **Graph:** Neo4j Aura instance loaded from `triples/` via n10s; sample Cypher queries return expected structures (e.g., `MATCH (s)-[r:HAS_STATEMENT]->(stmt:Statement)-[:HAS_OBJECT]->(o) WHERE stmt.confidence > 0.8 RETURN s, r, stmt, o LIMIT 25`).
5. **Gold set:** `audit/gold/v1.0/` frozen with 120–150 triples, anchor-first JSONs, negative-space entries.
6. **Eval:** Notebook 04 produces strict F1, lenient F1, predicate-only F1, OC, Faithfulness, negative-space-violation count, all logged as Application Insights custom events.

Smoke-test sequence (any time during/after Week 3):
- `python -c "from src.triple_extraction.extraction import extract_chunk; print(extract_chunk('<short test sentence>'))"` returns a JSON triple list with anchor groundings.
- `n10s.rdf.import.inline(<turtle blob>, 'Turtle')` in Neo4j browser returns positive triples-loaded count.
- AI Search REST query against `ontology-predicates` with a known chunk returns a slice of 20–30 predicates including the obvious ones.

End-of-month deliverable: a one-page memo with the measured F1/OC/Faithfulness numbers + one Cypher query screenshot from Aura + a list of the top three failure modes observed, prioritised for month 2 work.
