# Pipeline Ordering: Orthodox ODKE+→TrustGraph vs. Inverted TrustGraph→ODKE+

A focused explainer on the architectural choice between the two natural orderings of TrustGraph’s ontology-slicing methodology and ODKE+‘s grounding methodology in a hybrid extraction pipeline. This document accompanies `few_shot_and_predicate_discovery_addendum.md`, where the underlying patterns are developed in detail; here the goal is to lay out the ordering question explicitly because the choice is consequential and the literature doesn’t address it directly.

-----

## 1. Why the question exists at all

TrustGraph and ODKE+ were designed independently for different parts of the same problem. TrustGraph’s contribution is **how to retrieve a relevant ontology slice and use it to constrain extraction at the storage and serving layer.** ODKE+’s contribution is **how to ground extracted triples against source text and corroborate them across evidence to achieve production precision.**

These are complementary, not redundant. A pipeline that uses both gets the best of each — TrustGraph’s slicing-driven recall behaviour combined with ODKE+’s grounding-driven precision behaviour. But composing them requires a choice: which one runs first?

The two natural orderings are:

- **Orthodox: ODKE+ → TrustGraph.** Run anchor-constrained extraction first (per ODKE+ and AEVS), ground the candidates against source text, store the result in a TrustGraph-shaped graph with PROV-O lineage. The constraint is at *generation time*; the storage layer just records what the constrained extractor produced.
- **Inverted: TrustGraph → ODKE+.** Run ontology-slicing first (per TrustGraph’s Ontology RAG pattern) to retrieve a relevant slice of predicates and classes, do open extraction against that slice, then ground the resulting candidates against source text. The constraint is at *retrieval time*; grounding becomes filtration of an already-permissive extraction step.

These are not the same operation in a different order. They optimize for different things at different stages, and the trade-offs matter.

## 2. What each ordering actually does

### 2.1 The orthodox flow: ODKE+ first, TrustGraph storage after

The orthodox flow follows ODKE+‘s production architecture from Apple’s published pipeline (arXiv:2509.04696) closely. The five-stage shape:

1. **Extraction Initiator detects what needs extracting** — freshness signals, missing-fact detection, document selection.
1. **Schema-constrained extraction** — per-entity-type ontology snippets (the Phase 0 cache), LLM extractor produces structured JSON triples, anchor-constrained per AEVS for character-level provenance.
1. **Grounder verification** — second LLM acts as a True/False judge against source text, retains only triples explicitly supported by the chunk.
1. **Corroboration and scoring** — aggregate across multiple evidence sources, normalize values, score by extractor type + frequency + confidence using a learned ranker.
1. **TrustGraph storage** — write to default graph (facts) and `urn:graph:source` (PROV-O lineage), with retrieval traces accumulating in `urn:graph:retrieval` over time as the graph is queried.

In the orthodox flow the **extraction itself is precision-critical** because the slice is mechanically constraining what the LLM can produce. The Grounder confirms what was already constrained. The corroborator weighs evidence. TrustGraph storage is downstream of all extraction quality decisions.

The properties this gets you:

- Hallucinations are bounded **at generation time** — the LLM’s output space is the slice, plus AEVS-style anchor restrictions. Anything outside that bound either gets rejected during generation or fails grounding.
- Provenance is enforced **as a generation contract** — every triple element is bound to a character span in the source as part of the extraction step itself.
- The story of “why is this triple in the graph” is clean — extractor produced it; Grounder said True; corroborator scored it; we trusted the corroborator. Each step is auditable in isolation.

### 2.2 The inverted flow: TrustGraph slicing first, ODKE+ grounding after

The inverted flow centers TrustGraph’s Ontology RAG pattern as the operative constraint:

1. **Slice retrieval** — given a chunk, retrieve a relevant ontology slice (predicates, classes, possibly hierarchical expansions) using vector similarity + multi-view retrieval + graph-aware traversal.
1. **Open extraction against the slice** — the LLM is told what predicates and classes are in scope but is otherwise relatively free. Output candidate triples that conform to the slice but may not be tightly anchor-bound.
1. **ODKE+-style grounding** — second LLM verifies each candidate against source text. This is the precision step.
1. **Corroboration and storage** — aggregate, score, write to graph.

In the inverted flow the **slice is the operative constraint** and grounding becomes filtration. Slicing answers “what predicates *might* apply”; extraction answers “what holds within that space”; grounding answers “of these candidates, which are actually supported.”

The properties this gets you:

- Slice quality dominates extraction quality. If the slice is good, extraction is well-bounded; if the slice is incomplete, the extractor either hallucinates or skips facts — the Grounder doesn’t know about either failure.
- Iteration speed is higher. Slice tuning is the dominant development loop, and it’s measurable (see Part D in the addendum). You’re tweaking one thing rather than juggling extraction prompts, anchor constraints, ontology snippets, and grounder thresholds simultaneously.
- The Grounder absorbs more error. It’s catching hallucinations that the orthodox flow would have prevented at generation time. The Grounder is good but not infallible — ODKE+’s own ablations show it cuts hallucinations 35%, which is the upper bound on what verification-after-the-fact can do.

## 3. The three things that change between orderings

### 3.1 Where hallucinations are caught

Orthodox: at generation time. Anchor constraints and slice constraints mechanically bound what the LLM can produce. Hallucinations can’t form because the search space doesn’t contain them.

Inverted: at grounding time. The LLM produces freely against the slice; hallucinations are caught downstream as the Grounder rejects unsupported triples.

The two failure modes are different:

- **Orthodox failure**: the constraint was too tight, the LLM couldn’t express a real fact, the triple is missing from the graph entirely. (Recall risk.)
- **Inverted failure**: the slice steered the LLM toward a wrong-but-plausible triple, the Grounder couldn’t tell the difference because the surface text supports a weaker version of the claim, the wrong triple ends up in the graph. (Precision risk.)

### 3.2 The information available to the Grounder

Orthodox: the Grounder sees a triple that was produced under known anchor constraints and known type restrictions. Its job is verification against source text. Easy to design, easy to interpret.

Inverted: the Grounder sees a triple that was produced from a slice retrieval whose quality you may not know — the Grounder doesn’t see the slice, just the triple and the source. If the slice was bad, the Grounder still has to do the work of catching bad triples without knowing why they’re bad. This is fine when grounding is a strong signal (clear source text, well-defined predicates). It gets harder when the source supports a weaker version of the triple than the slice steered the LLM toward.

### 3.3 The auditability of failure

Orthodox: when something goes wrong, you can localize the bug. The extractor produced a triple that the Grounder marked True; the Grounder must have been wrong; check its prompt and threshold.

Inverted: more diffuse story. The slice retrieval included these predicates; the extractor produced this triple; the Grounder accepted it. The bug could be in any of three places. PROV-O lineage helps but doesn’t fully disambiguate — you’d need to log the slice contents per chunk, the extractor’s reasoning, and the Grounder’s verdict to do root-cause analysis cleanly.

## 4. Where the inverted flow is actually better

The orthodox flow isn’t obviously superior. The inversion has real advantages in some scenarios that are worth being honest about.

**Slice-coverage problems surface earlier.** In the orthodox flow, if the slice misses a relevant predicate, you don’t find out until extraction quietly fails to use it — and depending on eval coverage, you might never find out. In the inverted flow, the extractor’s behaviour against the slice is the *first* signal of slice quality. You see immediately when the slice is too narrow because the LLM either hallucinates predicates or refuses to extract obvious facts.

**It plays to TrustGraph’s design strengths.** TrustGraph’s whole architectural argument is that retrieval-first patterns are how you handle context-window economics at scale. The inverted flow leans into that — you’re treating the ontology as something you query, not something you compile into every prompt.

**Iterative slice tuning is a tractable development loop.** Slice quality dominates output quality, which means your iteration target is “make the slice better” — measurable, objective, easy to evaluate. The orthodox flow has more dials (extractor prompts, anchor discovery, ontology snippets, grounder), and during a pilot the additional flexibility creates more places for things to go wrong.

**It maps cleanly to a property-graph endgame.** Pipelines targeting Neo4j (via neosemantics for RDF round-trip) are loading a flat list of vetted triples with provenance attached — which is what the inverted flow’s output naturally is. The orthodox flow’s audit value relies on RDF-named-graph-style lineage queries that Neo4j emulates rather than serves natively. You lose less of the orthodox flow’s benefit in the inversion because property-graph storage was already going to truncate some of that benefit anyway.

## 5. Where the inverted flow becomes a problem

Three scenarios where the inversion is risky enough to warrant flipping back to orthodox for the affected predicates:

**Scenario A: Slice retrieval is unreliable on edge cases.** If your corpus has chunks where vector retrieval against the ontology consistently surfaces the wrong slice — for example, news chunks about acquisitions that retrieve sports-event predicates because of a spurious lexical match — the extractor will produce nonsense and the Grounder has to catch it all. Grounder false-acceptance rates climb when triples are syntactically clean but semantically wrong.

**Scenario B: Predicates are genuinely ambiguous and need tight type constraints.** If two predicates in your ontology have overlapping definitions and only domain/range typing distinguishes them (`partneredWith` vs. `acquired` for chunks where the surface text is “joined forces with”), the orthodox flow’s type-constrained extraction prevents the LLM from picking the wrong one. The inverted flow lets the LLM pick freely from whatever the slice includes, and the Grounder typically can’t tell a wrong-predicate triple from a right-predicate triple if both are surface-supported.

**Scenario C: You need character-level provenance.** AEVS-style anchor binding is much harder to reconstruct after the fact than to enforce during generation. If your downstream needs to point at specific source spans for every triple (regulated industry, legal/compliance use), the orthodox flow makes that contract enforceable; the inverted flow makes it a best-effort post-hoc reconstruction.

**The diagnostic question** that determines which scenario you’re in: *what fraction of your Grounder rejections are catching genuinely-wrong triples vs. catching triples the extractor shouldn’t have produced in the first place?* A healthy Grounder rejection rate (around 5–15%, distributed across predicates) signals the inversion is working. A high rate (above 20%, clustered on specific predicates or chunk types) signals the slice is steering the extractor wrong in predictable ways — those are the predicates to migrate to orthodox ordering.

The companion `inversion_diagnostics.py` module measures all three scenarios directly and reports concrete recommended actions when any of them fires.

## 6. The pragmatic middle path

You don’t have to commit to one ordering for everything. A defensible hybrid:

- **Default path: inverted flow.** Slice → extract → ground → ship. Cheap, fast, well-suited to news-style corpora, plays to TrustGraph’s design strengths.
- **Reserved path: orthodox flow for high-precision predicates.** A handful of predicates where wrong triples have outsized downstream cost (financial figures, attribution, leadership succession, named events with legal/compliance implications) get the AEVS-style anchor-constrained treatment up front. These are typically 10–20% of your predicate set but generate 60–80% of the audit risk.

The hybrid preserves the iteration speed and recall benefits of the inverted flow on the bulk of the work while giving high-stakes predicates the tighter contract. PROV-O lineage records which path each triple went through (different `prov:wasAssociatedWith` agents identify the orthodox vs. inverted extractor), so the eval and audit story stays clean.

## 7. The decision framework, stated plainly

The choice between orderings can be expressed as a checklist. For each consideration, the orthodox or the inverted flow has a clear answer:

|Consideration                                   |Orthodox flow wins|Inverted flow wins|
|------------------------------------------------|------------------|------------------|
|Domain has tight provenance requirements        |✓                 |                  |
|Predicates are ambiguous and type-distinguished |✓                 |                  |
|Slice retrieval has been thoroughly tuned       |✓                 |                  |
|Pilot/exploratory phase, iteration speed matters|                  |✓                 |
|News/general-knowledge domain (forgiving)       |                  |✓                 |
|Property-graph (Neo4j) endgame                  |                  |✓                 |
|Grounder/Corroborator are well-calibrated       |                  |✓                 |
|TrustGraph platform investment already made     |                  |✓                 |

Most rows have a winner. A handful (provenance requirements, predicate ambiguity) decisively favour orthodox; a handful (iteration speed, domain forgivingness) decisively favour inverted. The composite score is what your specific situation needs.

For a typical news/SEM pilot heading toward Neo4j: inverted flow as the default, with diagnostic monitoring (per the inversion_diagnostics module) to catch the predicates that should have been orthodox. This is what most pilots converge on after the first round of evaluation.

For a regulated-domain pilot (legal, biomedical, financial compliance) heading toward an RDF triple store with strict audit requirements: orthodox flow as the default, accepting the slower iteration in exchange for the tighter contract. This is what most compliance-driven projects converge on.

## 8. The conceptual core, in one paragraph

The orthodox ordering treats extraction as the precision-critical step, with slicing and anchor constraints as machinery that prevents bad extraction in the first place. The inverted ordering treats slicing as the recall-critical step, with grounding as machinery that catches bad extraction after the fact. Neither is universally correct. Both work. The real question is which class of failure mode (recall miss from over-tight constraints, or precision miss from over-loose constraints with imperfect grounding) your domain and downstream consumers can better tolerate. News-style corpora with property-graph storage tend to tolerate the inverted flow’s failure mode well; regulated-domain corpora with RDF storage tend to need the orthodox flow’s tighter contract. Most pilots can adopt the inversion as a default and migrate specific predicates to the orthodox flow when measurement shows they need it.

-----

## Sources

- Khorshidi et al., *ODKE+: Ontology-Guided Open-Domain Knowledge Extraction with LLMs*, Apple, 2025 (arXiv:2509.04696). Production extraction architecture; per-entity-type ontology snippets; Grounder + Corroborator design; 98.8% precision in production; Grounder reduces hallucinations 35%.
- Yang et al., *Grounded Knowledge Graph Extraction via LLMs: An Anchor-Constrained Framework with Provenance Tracking* (AEVS), MDPI Computers 15(3):178, 2026. Three-stage anchor-extraction-verification framework; ablation showing anchor-based extraction is the dominant F1 contributor (+0.188–0.324).
- TrustGraph documentation, *Ontology RAG: Schema-Driven Knowledge Extraction*. Slicing pattern, retrieval-first orientation, named-graph storage with PROV-O.
- Pivovarov et al., *Wikontic: Constructing Wikidata-Aligned, Ontology-Aware Knowledge Graphs with Large Language Models*, EACL 2026 (arXiv:2512.00590). Two-stage open-then-refine extraction, <1,000 output tokens per chunk.
- Zhang and Soh, *Extract, Define, Canonicalize (EDC): An LLM-based Framework for Knowledge Graph Construction*, EMNLP 2024. Three-phase open-extraction → definition → canonicalization pattern, comparable to the inverted flow at the methodology level.
- W3C, *PROV-O: The PROV Ontology*. Lineage as the connective tissue between extraction-produced and storage-stored triples regardless of ordering.
