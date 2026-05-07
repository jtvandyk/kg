# Agentic Platform over a Neo4j Property Graph

Architecture reference for an interactive, browser-based platform that lets users query a Neo4j property graph in natural language and see results as a synchronized graph view, map view, and plain-text synthesis. Targeted at Azure.

-----

## 1. High-level architecture

Three loosely coupled layers so pieces can be swapped:

**Data layer (Azure + Neo4j)**

- Neo4j AuraDB Enterprise on Azure, or self-hosted Neo4j on AKS if you need VNet isolation and custom plugins (APOC, GDS, n10s for RDF). AuraDB is easier; AKS gives control over GDS memory tuning and tools like Bloom/NeoDash.
- Azure Blob Storage (ADLS Gen2) for raw documents, embeddings cache, serialized subgraph exports.
- Azure AI Search (or pgvector on Azure Postgres) for hybrid retrieval — text → candidate node IDs before hitting Cypher. This matters more than people expect.

**Agent + orchestration layer**

- FastAPI on Azure Container Apps (cheaper than AKS for this; scales to zero if needed).
- LangGraph or a lightweight custom orchestrator. Custom is often better — LangGraph’s abstractions get in the way when debugging Cypher.
- Azure OpenAI (GPT-4.1 or Claude via Azure Marketplace) for NL→Cypher; smaller/cheaper model for synthesis.

**Frontend (browser, WebGL)**

- React + Vite, served from Azure Static Web Apps.
- Three panes sharing state via a single subgraph store (Zustand): graph, map, synthesis.

-----

## 2. Agent loop

Plain text → Cypher is harder than demos suggest. A pipeline that holds up in production:

### 2.1 Schema-aware retrieval

- Maintain a `schema_descriptions` collection in AI Search: one document per node label and relationship type, with properties, types, example values, common query patterns, and 2–3 example Cypher snippets.
- Embed description + example questions. Retrieve top-K (K≈8) per query and inject as a compact schema fragment, not raw JSON.
- Refresh from `CALL db.schema.visualization()` + an LLM pass to write prose, human-reviewed before commit. Treat schema docs as code.

### 2.2 Entity linking (do this *before* Cypher generation)

This is where most NL→Cypher systems quietly fail. “Sarah’s reports” → `MATCH (p:Person {name:'Sarah'})` returns nothing because she’s “Sarah Chen”.

1. Extract entity mentions with a cheap LLM call (structured output: mention text + likely type).
1. Hybrid search (BM25 + vector) over a `node_index` containing display name, aliases, short context blurb. Top-5 candidates per mention.
1. Rerank with a small model given question context. Below threshold → surface disambiguation UI (“Sarah Chen (CFO) or Sarah Patel (Engineer)?”).
1. Pass resolved IDs into the Cypher prompt as a binding table.

### 2.3 Cypher generation prompt

- **System**: role, hard constraints (always `LIMIT`, never unlabeled `MATCH`, parameterize, read-only), output JSON with `cypher`, `params`, `rationale`.
- Schema fragment from retrieval.
- Resolved entity bindings.
- 3–5 few-shot examples *of the same intent class* (count, path, neighborhood, aggregation). Classify intent with a cheap call first; retrieve examples accordingly.
- The user question.

### 2.4 Validation gates (in order)

1. JSON parses, has required fields.
1. Cypher parses (`cypher-parser` binding, or `EXPLAIN` against Neo4j — free, catches schema errors).
1. AST inspection: no write clauses, has `LIMIT`, no `MATCH ()` without labels, no unintended cartesian products.
1. **Permission injection**: append tenant/ACL `WHERE` clauses to every `MATCH`. Never trust the LLM to do this.
1. Execute with query timeout (5–10s) and row limit.

### 2.5 Self-correction

- One retry with the error message + original Cypher in context.
- Second failure → return structured “I couldn’t translate this — here’s what I tried and why” rather than a third attempt. Users prefer honest failure to slow failure.

### 2.6 Subgraph shaping

Wrap the user’s query so the visualization gets context, not a result table:

```cypher
CALL { <user_query> }
WITH collect(DISTINCT n) AS seed_nodes
UNWIND seed_nodes AS s
OPTIONAL MATCH (s)-[r]-(neighbor)
WHERE <permission_clause>
RETURN seed_nodes,
       collect(DISTINCT r)        AS rels,
       collect(DISTINCT neighbor) AS context
LIMIT 500
```

Cap visually at ~500 nodes. Cosmograph can render 100k+, but humans can’t.

-----

## 3. Visualization

- **Cosmograph** for the main graph pane. WebGL, scales well, has React bindings. **Sigma.js** with WebGL renderer is the more mature alternative for finer interaction control.
- **Kepler.gl** if geospatial is rich (clusters, heatmaps, time animation). It’s heavy.
- **Leaflet + deck.gl** is lighter and composes better with custom UI. For a business-people-and-offices use case, deck.gl `ArcLayer` between offices is genuinely useful.
- **Bidirectional selection** (graph ↔ map ↔ synthesis) is the feature that makes the platform feel cohesive instead of like three widgets.

-----

## 4. Synthesis paragraph (two passes)

### 4.1 Network statistics — Neo4j GDS, server-side

Project the subgraph into GDS as a named graph scoped to the request, run algos, drop the projection. Budget 200–500ms. Cache by subgraph hash.

- Always: node/edge counts, density, connected components (count + size distribution), degree distribution (min/median/max/top-5).
- If >20 nodes: Louvain communities (count + sizes).
- If question implies importance: PageRank or betweenness (sample-based), top-5.
- If question implies paths: shortest path stats between key entities.

Don’t ask the LLM to compute these. It will get them wrong.

### 4.2 Property aggregation

- Per node label in the result: count; top-N (N=5) for categoricals; min/max/median for numerics; date ranges; distinct counts for high-cardinality.
- Per relationship type: count; weight stats if weighted.
- Geospatial: bounding box, centroid, DBSCAN cluster count if >10 points.
- Cross-tabs only if the question asked for them.

### 4.3 LLM synthesis

Template:

> “A user asked: {question}. The subgraph contains {n_nodes} nodes and {n_edges} edges. Network structure: {stats_json}. Property distributions: {props_json}. Resolved entities: {entities}. Write 1–2 paragraphs (max 150 words). Lead with the direct answer. Mention structural features (communities, hubs, isolates) only if meaningful. Reference specific entities by name. Output JSON: {summary, entity_spans: [{entity_id, start, end}]}.”

The `entity_spans` enables click-to-highlight from synthesis back to the graph.

**Grounding check.** Verify every named entity appears in the node set; verify numbers in the summary match the stats JSON. Regex extract + compare catches most drift.

-----

## 5. Azure deployment topology

Four tiers in a single VNet, clear public/private split.

### 5.1 Public tier

- **Azure Front Door + WAF**: global edge, TLS, WAF rules. Routes `/` → Static Web Apps, `/api/*` → Container Apps. Single hostname, DDoS protection, canary rollouts.

### 5.2 Application tier — Azure Container Apps

- `agent-api`: FastAPI, scales 1–10 on HTTP concurrency. NL→Cypher loop, GDS calls, synthesis. Min replicas = 1 (cold starts hurt UX).
- `worker`: KEDA-scaled on Service Bus queue. Async exports, embedding refreshes, eval runs.

Container Apps over AKS: managed Dapr if needed, built-in revisions/traffic splitting, no node pool management. Move to AKS only if outgrown or if you need GPU-colocated inference.

### 5.3 Data tier (private endpoints only)

- **Neo4j**: AuraDB Enterprise on Azure with VNet peering, OR Neo4j Enterprise on a 3-node AKS StatefulSet with Premium SSD v2 if you need GDS Enterprise on graphs >10M nodes. AuraDB until you can’t.
- **Azure AI Search** (Standard tier minimum for private endpoints): hybrid retrieval over node descriptions and document chunks.
- **Azure Database for PostgreSQL Flexible Server**: app metadata — users, saved queries, eval sets, audit log. Don’t put this in Neo4j.
- **Azure Blob Storage (ADLS Gen2)**: raw docs, embedding cache, subgraph snapshots. Lifecycle: Cool after 30d, Archive after 180d.
- **Azure Cache for Redis**: query result cache (key = hash of normalized Cypher + params), session state, rate limiting.

### 5.4 AI tier

- **Azure OpenAI**, same region as Container Apps. Two deployments: frontier model for Cypher, cheaper model (e.g. GPT-4.1-mini) for synthesis and entity-linking rerank.
- **Azure AI Content Safety** in front of user input if exposed beyond trusted users.

### 5.5 Cross-cutting

- **Managed Identity** everywhere. No connection strings in env vars. Container Apps → Key Vault → Neo4j password, OpenAI key.
- **App Insights + Log Analytics**. Trace every agent run: question, generated Cypher, retry count, per-stage latency, final node count. Your debugging lifeline.
- **CI/CD**: GitHub Actions or Azure DevOps. **IaC**: Bicep (AVM modules are solid) or Terraform.
- **Azure API Management** between Front Door and Container Apps if you need per-tenant rate limits or want to expose the agent as a product API.

### 5.6 Rough monthly cost (small production, one region)

|Component                   |Approx. cost                |
|----------------------------|----------------------------|
|AuraDB Pro                  |$1.5–3k                     |
|Container Apps              |$200–500                    |
|AI Search (Standard)        |$250                        |
|Postgres Flex               |$150                        |
|Redis Basic                 |$50                         |
|Azure OpenAI (usage)        |$500–2k                     |
|Front Door + Static Web Apps|$100                        |
|**Total**                   |**~$3–7k/mo** at the low end|

-----

## 6. Frontend state management

The trap: treating graph, map, and synthesis as three separate apps sharing a screen. They need one source of truth.

### 6.1 Store shape (Zustand, single store)

```
{
  query:    { text, status, error, generatedCypher, retryCount },
  subgraph: { nodes, edges, stats, propertyAggregates, synthesis },
  selection:{ nodeIds: Set, edgeIds: Set, source: 'graph'|'map'|'text' },
  hover:    { nodeId, source },
  filters:  { nodeTypes, edgeTypes, dateRange, geoBounds },
  view:     { graphLayout, mapViewport, panelSizes, syncMapToGraph: bool },
  history:  { queries: [], current: index }
}
```

- **Zustand** over Redux (boilerplate not worth it) and over Jotai (you have a single coherent state, not scattered atoms).
- **TanStack Query** sits next to Zustand for server cache (query results, saved subgraphs, schema metadata). Don’t put server data in Zustand.

### 6.2 The selection bus

Every view reads `selection` and writes via a single `setSelection(ids, source)` action. The `source` field prevents feedback loops — when the map updates selection, the graph view sees the change but doesn’t re-broadcast.

**Cross-view highlighting in practice:**

- Click node in graph → `setSelection([id], 'graph')` → map pans + pulses marker → synthesis panel scrolls to and highlights the relevant sentence (using `entity_spans` from the synthesis output).
- Lasso on map → `setSelection(ids, 'map')` → graph dims non-selected → synthesis regenerates a *focused* paragraph for the selection (~500ms LLM call).
- Click entity in synthesis text → flow runs the other direction.

### 6.3 Performance

- Subgraphs >few hundred nodes: keep node/edge arrays as typed arrays (`Float32Array` for positions) outside React’s render path. Cosmograph wants this anyway.
- Memoize selectors aggressively. `useShallow` for components reading multiple slices.
- Web Worker for client-side layout if you ever do force-directed in the browser. Cosmograph handles internally; do it yourself if you swap to Sigma.
- Virtualize the synthesis panel only if showing multiple paragraphs or long property tables.

### 6.4 URL state

Serialize `query.text`, `selection.nodeIds`, `view.mapViewport` into the URL. Shareable links are the single biggest UX win for an analytical tool and cost almost nothing.

### 6.5 Undo/redo

The `history` slice gives back/forward over queries. Don’t try to undo individual selections — users don’t expect it and it complicates the store.

-----

## 7. Decisions to make early

- **Auth model.** Are subgraphs filtered by user permissions? If yes, build that into Cypher generation as a mandatory `WHERE` clause injected post-LLM, never trusted to the LLM.
- **Latency budget.** End-to-end NL → visualized subgraph in <5s is achievable; <2s requires caching common query patterns.
- **Evaluation set.** Build 50–100 (question, expected Cypher, expected node set) tuples *before* tuning prompts. Otherwise you’re flying blind.
- **Schema doc ownership.** Who reviews the auto-generated schema descriptions? Stale schema docs = silent retrieval failures.
- **Cost ceilings.** Set per-tenant token budgets in Redis. One runaway recursive Cypher request can burn through a day’s OpenAI budget.

-----

## 8. Build order suggestion

1. Static schema + handwritten Cypher templates → frontend with all three panes wired to the selection bus. Prove the UX without the agent.
1. Add NL→Cypher with no entity linking, no validation. Measure failure modes against a small eval set.
1. Add entity linking, validation gates, retry. Re-measure.
1. Add GDS stats + synthesis with grounding checks.
1. Harden: auth, rate limits, observability, cost controls.
1. Optimize: caching, prompt compression, smaller models for sub-tasks.

-----

## 9. Team execution: realistic plan for 2 DS + 1 DE

This is doable for a small team but not on the timeline most people imagine. The architecture demands real specialization in two areas — production frontend engineering and cloud operations — that data scientists and data engineers typically don’t have.

### 9.1 Work distribution by discipline

|Discipline                                                                       |Share of work|Owned by                   |
|---------------------------------------------------------------------------------|-------------|---------------------------|
|Data science / ML / graph (agent loop, prompts, GDS, eval, entity linking)       |~30%         |DS team — core strength    |
|Data engineering (Neo4j schema, ingestion, embedding refresh, AI Search indexing)|~20%         |DE — core strength         |
|Backend (FastAPI, auth, caching, async workers, API design)                      |~20%         |DE or DS with backend chops|
|Frontend (React, Zustand, Cosmograph, deck.gl, synchronized state)               |~20%         |**Gap**                    |
|DevOps / cloud (Bicep, networking, managed identity, observability, CI/CD)       |~10%         |**Gap**                    |

Roughly half the work sits outside the team’s core strengths. Learnable, but learning while shipping production systems is slow and produces fragile output.

### 9.2 What AI coding assistants actually change

Realistic productivity multiplier with good AI tooling: **1.5–2x on unfamiliar parts, ~1.2x on familiar parts**. Not 5x.

**Where they help:**

- Boilerplate in known patterns: Bicep modules, FastAPI scaffolding, React skeletons, Zustand setup.
- Cross-language translation (Python ↔ TypeScript, etc.).
- Debugging and explanation — pasting stack traces or confusing config and getting useful guidance. Often the highest-leverage use.
- Faster doc lookup for unfamiliar libraries.

**Where they won’t save you:**

- Architectural decisions — they’ll confidently suggest plausible-sounding wrong answers.
- Multi-service integration debugging (Neo4j auth + managed identity + Key Vault interactions). Grinding work no AI one-shots.
- Frontend UX polish — generated React works but tends generic, with quietly buggy interactions. The selection-bus pattern needs human judgment.
- Performance tuning: Cypher optimization, GDS memory, WebGL at scale.

### 9.3 Azure support tier

- **Initial build**: Pay-as-you-go with developer support ($29/mo) is fine.
- **In production with real users**: Standard ($100/mo) — response time matters when it’s not a side project.
- **Professional Direct ($1000/mo)**: overkill until you have material revenue or customer SLAs.
- **Neo4j support is the one that genuinely pays off.** AuraDB Enterprise includes it. If self-hosting on AKS, get a Neo4j support contract — running Enterprise without one is a bad bet for a small team.

### 9.4 Phased execution plan

Each phase delivers standalone value so you’re not betting everything on a 9-month integration.

**Phase 1 — Prove the agent loop (6–10 weeks).** Local Neo4j or AuraDB Free, FastAPI, basic React UI with one graph view, Azure OpenAI. Build the eval set first. Target ~80% accuracy on NL→Cypher. **If this doesn’t work, nothing else matters — do it first.**

**Phase 2 — Synthesis pipeline (4–6 weeks).** GDS stats, property aggregation, LLM synthesis, grounding checks. Still a basic frontend. End state: a working but ugly tool an internal user could get value from.

**Phase 3 — Production frontend (6–10 weeks).** Three-pane layout, map integration, selection bus, URL state. **Most likely point you’ll need outside help.** Either a contract frontend engineer for 2–3 months, or a serious learning commitment from a DS with frontend interest. If neither is available, scope down: keep graph + synthesis, add map only for specific use cases.

**Phase 4 — Azure productionization (4–6 weeks).** Move from laptop to the full topology. DE leads; AI assistants help with Bicep. Consider a short Azure consulting partner engagement for an architecture review — a few thousand dollars to sanity-check networking and identity design before scale is cheap insurance.

**Phase 5 — Hardening and optimization (ongoing).** Never really ends.

**Total realistic timeline: 6–9 months to a production-quality system**, assuming nobody quits and scope doesn’t grow. If a stakeholder expects 3 months, have that conversation now.

### 9.5 Closing the two gaps

**Frontend** (in order of preference):

1. Hire a frontend contractor for Phase 3 (~$30–60k for 2–3 months of senior work). Highest quality, fastest, most expensive.
1. One DS commits to becoming the frontend person. Builds long-term capability but slower; only realistic if that person is genuinely interested.
1. Aggressively scope down. Use a pre-built graph viz tool (Neo4j Bloom, yWorks, Linkurious) and accept the constraints. You lose the synchronized three-pane experience but you ship.

**Cloud infrastructure:**

1. DE learns Bicep + Container Apps + networking. Very achievable — normal modern DE territory.
1. One-time Azure partner engagement for initial setup + handoff (~$15–30k). Clean foundation, faster start.
1. Simplify the topology. Skip Front Door and API Management; run on App Service instead of Container Apps for Phase 1. Graduate later.

### 9.6 The scoped-down alternative worth considering

Before committing to the full vision, ask whether you actually need it. The architecture in §1–7 is what a series-B startup productizing this for external customers would build. If real users are 10 internal analysts, it may be over-engineered.

**80%-of-the-value version:**

- Neo4j AuraDB + Azure OpenAI + single FastAPI service + basic React app on Azure App Service.
- No selection bus, no map view (or simple Leaflet without sync), no Front Door, no Container Apps.
- Manual deployment, basic auth, minimal observability.

**A team your size can ship that in 3–4 months** and learn what users actually want before investing in the full topology. Phase 2 of the real product is then informed by usage rather than speculation.

Decision driver: **who are the users, how many, and what does success look like in 6 months?** Answer that before picking which version to build.
