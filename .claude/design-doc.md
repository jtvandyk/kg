# Addendum: Few-Shot Prompt Patterns and Predicate Discovery for ODKE+/TrustGraph Pipelines

This is a companion to the earlier lit review. Focused on two practical questions:

1. **Few-shot prompt patterns** that combine ontology grounding with trust/provenance signals at extraction time.
1. **Predicate discovery from a corpus** — how to mine candidate predicates and prune them down to a TrustGraph-compatible OWL property set.

All prompts shown below are either lifted from published systems or are direct adaptations annotated as such. Source citations are inline.

-----

## Part A. Few-Shot Triplet Extraction Prompts

Three prompt families are worth knowing, in increasing order of trust signal:

1. **Static few-shot** (baseline) — examples stay the same across inputs.
1. **Dynamic KB-context few-shot** (Papaluca et al., KaLLM 2024) — examples are retrieved per input from a KB.
1. **Ontology-snippet + grounding-output** (ODKE+ archetype) — schema constraint in the prompt, structured grounding fields in the output.
1. **Anchor-constrained selection** (AEVS archetype) — closed vocabulary with provenance fields.

### A.1 Static few-shot baseline (Papaluca et al. base prompt)

Useful as the *floor* of performance; helpful to know because it clarifies exactly what the dynamic and ontology-aware variants improve on.

```
Some text is provided below. Extract up to {max_triplets} knowledge
triplets in the form (subject, predicate, object) from the text.
---
Examples:
Text: Abilene, Texas is in the United States.
Triplets:
(abilene texas, country, united states)

Text: The United States includes the ethnic group of African
Americans and is the birthplace of Abrahm A Ribicoff who is
married to Casey Ribicoff.
Triplets:
(abrahm a. ribicoff, spouse, casey ribicoff)
(abrahm a. ribicoff, birth places, united states)
(united states, ethnic group, african americans)
---
Text: {text}
Triplets:
```

**Empirical floor:** in Papaluca et al.’s study, even GPT-4 with this 2-shot prompt landed at F1 = 0.156 on WebNLG and 0.007 on NYT. Static few-shot alone is not enough for any production use.

### A.2 Dynamic KB-context few-shot (“0.5-shot”)

This is the technique that pushed open-source LLMs into the same range as fine-tuned models. The key trick: don’t hand-pick examples; **retrieve them per-input from the KB.**

The prompt:

```
Some text and some context triplets in the form
(subject, predicate, object) are provided below.

Firstly, select the context triplets that are relevant to
the input text.
Then, extract up to {max_triplets} knowledge triplets in the
form (subject, predicate, object) contained in the text taking
inspiration from the context triplets selected.
---
Text: {text}
Context Triplets:
{context_triplets}
Triplets:
```

The retrieval pipeline:

1. Index every triplet in the KB by encoding `"{subject} {predicate} {object}"` with a sentence encoder (MiniLM or stronger).
1. At inference, encode the input text the same way; cosine-similarity-search to retrieve top-N triplets.
1. **Crucial detail:** within those top-N, take *at most two per relation type*. This forces relational diversity in the prompt and prevents the LLM from collapsing onto a single predicate.

**Empirical impact:** F1 improvement is dramatic and is largely model-agnostic — even GPT-2 base became competitive with raw GPT-4 once context was added. Performance scales **linearly** with retrieval quality but only **logarithmically** with model size; investment in the retriever beats investment in the model.

### A.3 KB-context with full sentence-triplet pair examples (“5-shot”)

Same idea, but each retrieved example is a `(sentence, triplets)` pair rather than just triplets. The LLM sees both *what to extract* and *how that pattern looks in source text*.

```
Some text is provided below. Extract up to {max_triplets} knowledge
triplets in the form (subject, predicate, object) from the text.
---
{retrieved_examples_block}
---
Text: {text}
Triplets:
```

Where `{retrieved_examples_block}` is N retrieved pairs:

```
Text: {example_sentence_1}
Triplets:
{example_triplets_1}

Text: {example_sentence_2}
Triplets:
{example_triplets_2}
...
```

**The N=5 sweet spot:** Papaluca et al. report that 5 retrieved sentence-triplet pairs is the practical optimum. More dilutes; fewer reduces pattern coverage. With 5, LLaMA-65B closed most of the gap to fine-tuned baselines on NYT (a notably difficult dataset).

### A.4 Ontology-snippet + grounding-output (ODKE+ archetype)

This is the production pattern. Two changes from the dynamic few-shot above:

1. The prompt carries a **per-entity-type ontology snippet** (predicates allowed for this type, with descriptions, qualifiers, and required normalization units).
1. The output schema includes **answer**, **qualifiers**, **normalized_answer**, and **normalization_unit** fields per fact.

The full extractor prompt (from ODKE+ Appendix A, lightly reformatted):

```
You are an accurate information extraction system. Your task is
to extract and map facts from a provided input passage. The
mapping will be guided by a provided input ontology.

Response Format:
- Return the extracted facts in a valid JSON dictionary.
- Keys must match properties from the Input Ontology with
  supporting mentions in the passage.
- Values should be lists of JSON objects. Each object may include:
  - "answer" (required): Shortest surface form from passage.
  - "qualifiers" (optional): Dictionary of related qualifier
    fields.
  - "normalized_answer" (optional): If normalization is required
    per ontology.
  - "normalization_unit" (optional): Corresponds to normalized
    value unit.

Important Notes:
- Extract only facts explicitly mentioned in the passage.
- Do not infer or hallucinate facts or retrieve from memory.
- Validate and return only syntactically correct JSON.

# Start Input Passage
{passage}
# End Input Passage

# Start Input Ontology
{ontology_snippet}
# End Input Ontology
```

Example `{ontology_snippet}` for a Person entity (excerpted from ODKE+):

```
date of birth: Property relating an organism to its date of birth.
place of birth: Property relating an organism to its place of birth.
date of death: Property relating an organism to its date of death.
occupation: Property relating a person to one of their occupations.
educated at: Property relating a person to their place of education.,
    qualifiers: [academic degree, start time, end time]
spouse: Property relating a person to their marriage relationships.,
    qualifiers: [start time, end time, end cause]
child: Property relating a parent to their child.
height: Property relating an entity to its height,
    need_normalization: True, normalization_unit: centimetre
```

Notice that the snippet carries:

- the predicate name in human-readable form
- a one-line description (this is what the LLM uses to disambiguate semantics)
- allowed qualifiers (the LLM is told which fields can attach to the fact)
- normalization config (units, formats — this is what makes the output ingestion-ready)

This is the format you want to target for any production pipeline. The qualifier and normalization fields are doing real work: they make Layer 3 (corroboration) trivial because every extraction comes pre-canonicalized.

### A.5 The Grounder prompt (verifier-as-judge)

Run this **immediately after** A.4. One LLM call per extracted triple. The output is a hard binary, not a probability — this is intentional, because LLM-reported probabilities are miscalibrated.

```
Given a context about a subject and a triple in the format of
<subject, predicate(qualifier: optional), object>, your task is
to verify if the given triple can be found from or grounded in
the context and only respond with True or False.

For some objects, they may have been listed there in form of a
list of objects, not single.

**Context:
{passage}

**Triple:
<{subject}, {predicate}, {object}>
```

**Three things this prompt gets right:**

1. No chain-of-thought, no reasoning — single-token output. This makes the call cheap and the answer auditable.
1. Explicit handling of list-valued objects (a common edge case where naive verifiers reject correct triples because the object is one of several listed values).
1. Decoupling: the verifier is a separate LLM call from the extractor, so the extractor’s JSON output is already structured before any verification overhead.

**Empirical impact in production (ODKE+):** adding the grounder reduces hallucinated extractions by 35%, and combining grounder + corroboration moves precision from 91% (raw extractor) to 98.8% (final).

### A.6 Anchor-constrained extraction (AEVS archetype)

Use this when faithfulness needs to be auditable to character offsets. Two prompts in sequence: anchor discovery, then grounded extraction.

**Anchor discovery prompt (from AEVS, Yang et al. 2026):**

```
Identify all anchors (meaningful information spans) in the text.

[Original Text]
{text}

[Available Schema Relations]
{schema_relations}

=== Anchor Types ===
- ENTITY: Named entities (people, places, organizations, products...)
- RELATION: Relation phrases (verbs or prepositional phrases
  expressing relationships)
- ATTRIBUTE: Attribute values (dates, numbers, titles, quantities...)

=== Rules ===
1. Identify ALL meaningful phrases with appropriate types
2. Relation phrases should be complete (e.g., "was born in" not split)
3. Provide PRECISE character positions (char_start, char_end)
4. For RELATION type: Map to schema relation if possible (CRITICAL)

=== Schema Mapping Examples ===
- "was born in" / "born in"             -> birthPlace
- "died in" / "passed away in"          -> deathPlace
- "founded" / "co-founded" / "established" -> founder
- "is located in" / "located in" / "is in" -> location
- "is the CEO of" / "leads" / "heads"   -> CEO

=== Output Format (JSON) ===
{"anchors": [{"text": "...", "type": "entity|relation|attribute",
"char_start": N, "char_end": M, "schema_mapping": "..."}]}
```

The output is then post-processed (validate position bounds, verify text-position consistency, validate schema mapping with fuzzy match if needed) before being passed to the grounded extraction prompt.

**Grounded extraction prompt (anchor-aware):**

```
Extract knowledge triplets from the text using the identified anchors.

[Original Text]
{text}

[Identified Anchors]
Entity Anchors (use as subject/object):
{entity_anchors_with_positions_and_types}

Relation Anchors (use for relations):
{relation_anchors_with_schema_mappings}

Attribute Anchors (use as object for attributes):
{attribute_anchors_with_positions_and_types}

=== EXTRACTION RULES ===
1. CRITICAL: Each triplet element MUST correspond to an anchor
   - Subject: Must match an ENTITY anchor
   - Relation: Use RELATION anchor's schema_mapping if available
   - Object: Must match an ENTITY or ATTRIBUTE anchor
2. GROUNDING: For each element, specify the source anchor
   - Include anchor_text and char_start/char_end positions
3. COVERAGE: Try to use ALL anchors in at least one triplet
4. NO HALLUCINATION: Only extract information present in text

=== Output Format (JSON) ===
{"triplets": [{
  "subject": "...", "relation": "...", "object": "...",
  "subject_grounding": {"anchor_text": "...",
                        "char_start": N, "char_end": M},
  "relation_grounding": {...},
  "object_grounding": {...},
  "confidence": 0.95
}]}
```

**Why the constraint works:** the LLM cannot generate a triple element that wasn’t pre-identified as an anchor. The search space drops from `Σ* × Σ* × Σ*` to `A_E × (A_R ∪ R) × (A_E ∪ A_T)`, which mechanically bounds hallucination. Yang et al. measured the dominant F1 contribution coming from this stage alone.

The character-level groundings are then *independently* re-verified by deterministic restoration matching (no LLM call needed for fully-restored triples). LLM-claimed groundings that fail restoration are treated as suspect and routed to the targeted verifier.

### A.7 Recommended composite few-shot prompt (production ready)

Combining the strongest properties of the four prompt families. Annotated.

```
You are an information extraction system. Extract facts from
the passage as JSON, strictly following the ontology and
grounding requirements.

# RULES
- Each fact must be supported by an explicit mention in the passage.
- Do not infer, paraphrase external knowledge, or fabricate facts.
- Each fact element must reference an anchor in the passage with
  its character span.
- Use only predicates listed in the ontology snippet for this
  entity type.
- Output valid JSON only.

# INPUT ONTOLOGY (subset for entity type: {entity_type})
{ontology_snippet}
# Includes per-predicate description, allowed qualifiers,
# and normalization config.

# RETRIEVED EXAMPLES (top-{N} similar passages from the KB)
{retrieved_sentence_triplet_pairs}
# At most 2 per relation type to maintain diversity.

# IDENTIFIED ANCHORS (precomputed)
{entity_anchors}
{relation_anchors_with_schema_mappings}
{attribute_anchors}

# PASSAGE
{passage}

# OUTPUT FORMAT (JSON)
{
  "facts": [
    {
      "predicate": "...",          # must be in ontology snippet
      "answer": "...",             # shortest surface form
      "normalized_answer": "...",  # if normalization required
      "normalization_unit": "...", # if applicable
      "qualifiers": {...},         # allowed per ontology
      "subject_grounding": {"anchor_text": "...",
                            "char_start": N, "char_end": M},
      "object_grounding": {"anchor_text": "...",
                           "char_start": N, "char_end": M}
    }
  ]
}
```

This composite gives you, in one call:

- **Schema constraint** (predicates, qualifiers, units from the ontology snippet)
- **Anchor constraint** (subject/object/relation must come from the anchor set)
- **Provenance** (character spans for every element)
- **Few-shot guidance** (retrieved sentence-triplet pairs)
- **Normalization** (canonical values are produced inline, not in a downstream pass)

Followed by the verifier-as-judge prompt (A.5), this gives you ODKE+’s precision profile with AEVS-style provenance, all in two LLM calls per chunk.

-----

## Part B. Predicate Discovery and Pruning

The challenge: you have a corpus of internal documents, and you don’t yet have the ontology. Naive approaches (just dump everything into an LLM and ask “what predicates exist?”) produce sprawling, drift-prone schemas. The literature now has three distinct, well-validated discovery strategies, plus a handful of pruning techniques.

### B.1 Three discovery strategies — when to use each

**Strategy 1: Open-IE then cluster (CESI-style canonicalization)**

Classical pipeline. Run an OpenIE extractor over the corpus, harvest `(NP, relation phrase, NP)` triples, cluster the relation phrases. Pre-LLM but still useful as a baseline because it surfaces *frequency* signals you can’t get from prompt-based approaches.

The CESI variant (Vashishth et al., WWW 2018) clusters using **embedding + side information**:

- Phrase embeddings (from KG-embedding methods like HolE)
- AMIE rule-mined relation equivalences (predicate `cityCapitalOfState` ↔ `isCapitalOf`)
- Relation domain/range type evidence from the OpenIE corpus

**Use when:** you have a corpus of millions of documents and want a *frequency-grounded* relation inventory before any LLM work. Open-IE is cheap; the resulting clusters tell you which predicates actually have evidence.

**Pitfall:** Open-IE relation phrases are noisy. “born in” / “was born at” / “place of origin” / “originated from” all need to merge. CESI solves this with embedding + side info; alternatives (CMVC, multi-view) extend it further. Without canonicalization, you end up with schema drift baked into the inventory.

**Strategy 2: Competency-question-driven discovery (Feng et al. 2024)**

This is the cleanest LLM-era pattern, and it integrates directly with TrustGraph’s OWL approach because it produces a Wikidata-aligned ontology by design. Four stages:

1. **CQ generation:** prompt LLM to generate competency questions from each document.
1. **Relation extraction from CQs:** prompt LLM to extract `(predicate, usage_description)` pairs from the CQs.
1. **Ontology matching:** for each candidate predicate, run vector similarity against pre-filtered Wikidata properties; LLM-as-judge confirms semantic match; keep matched predicate or mint new one.
1. **OWL formatting:** generate Turtle ontology with domain/range/comments.

The output is an OWL-formatted property set whose predicates are either Wikidata IRIs (interoperable with public KGs) or explicitly new minted predicates extending Wikidata.

**Why it works for TrustGraph specifically:** TrustGraph’s Ontology RAG mode requires an OWL ontology; Feng et al.’s pipeline produces exactly that, in Turtle format, and grounded in Wikidata. The two slot together with no glue code.

The four prompts (paraphrased from Feng et al. Appendix C):

**B.2.1 CQ generation prompt:**

```
Write competency questions based on the abstract-level concepts
in the document. Write questions that can be answered using
the document only.
Write up to {N} questions per document.

Below are examples and follow the same format when generating
competency questions:
####
Document: Douglas Noel Adams (11 March 1952 - 11 May 2001) was
an English author, humourist, and screenwriter, best known
for The Hitchhiker's Guide to the Galaxy (HHGTTG). [...]
####
Questions:
CQ1. What is the date of birth of Douglas Noel Adams?
CQ2. What is the date of death of Douglas Noel Adams?
CQ3. What is the occupation of Douglas Noel Adams?
CQ4. What is the country of citizenship of Douglas Noel Adams?
CQ5. What is the most notable work of Douglas Noel Adams?
CQ6. What is the original medium of The Hitchhiker's Guide to
     the Galaxy?
CQ7. In what year was The Hitchhiker's Guide to the Galaxy
     originally broadcast?
####
Document:
{doc}
####
Questions:
```

**B.2.2 Relation extraction prompt** (note the explicit instruction *not* to extract entities or classes — only relations between entities and literals):

```
You are an assistant in building a knowledge graph. Analyze the
following competency questions and identify all relationships
and concepts mentioned in the questions.

Extract relations first, then describe the usage of each
relation based on your understanding given the context of
competency questions.

Afterwards, extract all relation-related concepts.

You should only extract properties between entities and
literals, not entities themselves, or classes of entities.
Therefore, not all CQs contain valid properties.

Merge all relations into one list and all concepts into one
list. Do not reply using a complete sentence, and only give
the answer in the following format.

####
Document: {doc}
####
Questions: {CQs}
####
Relations:
(date of birth, The date on which the subject was born.)
(date of death, The date on which the subject died.)
(occupation, The occupation of a person.)
(country of citizenship, The country of which the subject is
   a citizen.)
(notable work, The most notable work of a person.)
(genre, The genre or type of work.)
(publication date, The date or period when a work was first
   published or released.)
(has part, Indicates that the subject has a certain part,
   component, or element.)
(series, Indicates that the subject is part of a series, such
   as a book series, film series, or television series.)
####
Document: {target_doc}
####
Questions: {target_CQs}
####
Relations:
```

**B.2.3 Ontology-matching prompt** (binary judge for predicate equivalence):

```
Decide if the two properties are semantically similar in an
ontology.

You should say yes if you decide that these properties are
similar, or if they are inverse properties.
Answer in "yes" or "no" only.

Property 1: {p1_name} — {p1_description}
Property 2: {p2_name} — {p2_description}
```

**B.2.4 OWL formatting prompt** (only used for predicates that didn’t match a Wikidata property — i.e., newly minted predicates):

```
Use the relations (properties) and their usage comments to
build an ontology in RDF format.

Don't provide anything other than an ontology in RDF format.
Infer and summarize classes for domain and range of the
relations across the concepts provided, and add these classes
to relations only if required for closure of relations.
For each relation, add relevant ontology entry for it.
Add rdfs:comment based on the usage comments.
Use wdt: namespace for all relations discovered.

@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix wikibase: <http://wikiba.se/ontology#> .
@prefix schema: <http://schema.org/> .
@prefix wd: <http://www.wikidata.org/entity/> .
@prefix wdt: <http://www.wikidata.org/prop/direct/> .

Use turtle syntax.

####
Relations:
(results, results of a competition such as sports or elections)
####
Ontology:
wdt:Results a wikibase:Property ;
    schema:description "results of a competition such as sports
        or elections" ;
    rdfs:label "results" ;
    rdfs:domain wd:referendum, wd:competition, wd:partyConference,
        wd:sportingEvent ;
    rdfs:range wd:electoralResult, wd:votingResult, wd:sportResult,
        wd:raceResult .
####
Relations:
{relation}
####
Ontology:
```

**Empirical results (Feng et al.):** F1 0.71/0.77/0.76 on Wiki-NRE/SciERC/WebNLG with target schema constrained, beating non-LLM baselines and EDC. With *no* schema constraint (i.e., new predicates allowed), F1 drops modestly (0.60/0.58/0.68) — the drop is partly because the broader schema captures predicates that aren’t in the test set’s gold annotation, not because of incorrectness.

**Strategy 3: Autonomous schema induction (AutoSchemaKG, Bai et al. 2025)**

The most aggressive LLM-driven approach. Triples and the schema are induced *simultaneously* through “conceptualization.” Entities, events, and concepts are first-class. Schema emerges by aggregating extracted instances into concept classes.

Scale evidence: 50M documents → 900M+ nodes, 5.9B edges, ATLAS family of KGs, **95% semantic alignment with human-crafted schemas, zero manual intervention.**

**Use when:** the corpus is web-scale (millions of docs) and the cost of a competency-question round-trip per document is prohibitive. The trade-off is less control: AutoSchemaKG will mint predicates aggressively and you’ll spend more effort on canonicalization downstream.

**The pattern (4 phases):**

1. **Input processing:** filter, segment, batch.
1. **Triple extraction:** prompt-based extraction of entity-entity and entity-event relations.
1. **Schema induction:** LLM-driven conceptualization — every entity and event is mapped to one or more abstract concept categories (the “concept” nodes are the emergent schema).
1. **KG construction:** integrate triples and concepts into a single graph.

**Why this is hard to use without LLM judgment:** AutoSchemaKG works because the conceptualization step *does* abstract — but the abstractions can be wrong (wrong granularity, wrong type level, missing axioms). For an enterprise KG where you control the source corpus, Strategy 2 (CQ-driven) is usually the right call because the human input cost is one-time and the resulting schema is auditable.

### B.2 Pruning the candidate predicate set

After discovery, you’ll have hundreds to thousands of candidate predicates. TrustGraph documentation explicitly recommends keeping the ontology to **5–10 well-defined classes with 50–200 predicates** for production extraction; more than that and the LLM extraction quality degrades visibly. Six pruning techniques are well-supported in the literature.

**P1. Frequency thresholding (works on Open-IE output)**

Drop predicates with fewer than `k` instances across the corpus (typical `k = 5–20` depending on corpus size). This is the AMIE support threshold approach (Galárraga et al.). It eliminates one-off paraphrases that don’t merit canonical predicate status.

```
For each candidate predicate p:
    instances(p) = count of triples in corpus using p
    if instances(p) < k:
        drop(p)
```

**P2. Embedding-based clustering and merging**

Embed every predicate’s description (from the relation extraction step) using a sentence transformer. Cluster predicates whose pairwise cosine similarity exceeds a threshold (Feng et al. used 0.85; CMVC uses adaptive thresholds via the Log-Jump algorithm). Pick the most-frequent member of each cluster as the canonical name.

```
For each pair (p_i, p_j):
    if cosine(embed(desc(p_i)), embed(desc(p_j))) >= τ:
        merge into cluster

For each cluster:
    pick canonical = argmax(frequency, members)
    rewrite all instances using non-canonical names to canonical
```

**P3. LLM-as-judge for pairwise equivalence**

This is the Feng et al. ontology-matching prompt (B.2.3). After embedding-based clustering produces candidate merges, run pairwise LLM-as-judge to confirm. The LLM catches inverse-relation pairs (`spouse_of` ↔ `married_to`) and same-meaning-different-domain pairs that embedding-based matching gets wrong.

**P4. Wikidata alignment**

Vector-search candidate predicates against the (filtered) Wikidata property catalog; for any candidate matching a Wikidata property at high similarity, *prefer the Wikidata IRI*. Result: predicates become Wikidata-interoperable IRIs, which TrustGraph’s OWL store can use directly.

Filtering tip from Feng et al.: pre-filter Wikidata to properties whose data type is *item, quantity, string, monolingual text, or point in time*. This cuts Wikidata’s full property catalog (12k+ properties) down to a manageable subset and removes ID/external-database properties that aren’t useful for general extraction.

**P5. Coverage-on-the-corpus filtering (TrustGraph principle)**

After all merging, evaluate each predicate against the corpus: how many documents would actually use it? Drop predicates with `corpus_coverage < threshold` because they can’t help extraction. This is the operational version of TrustGraph’s “keep the ontology focused” principle.

**P6. Ontology Conformance / Faithfulness pruning (Wesslund et al. 2026)**

If you can afford to run a small extraction pilot: extract triples using the candidate ontology, then measure two ontology-driven metrics:

- **Ontology Conformance (OC):** fraction of extracted triples whose predicate is in the ontology and whose subject/object match the predicate’s domain/range constraint.
- **Faithfulness (F):** fraction of extracted entities that actually exist in the source text. Verified with hybrid regex + LLM-as-judge (their hybrid drove apparent subject-hallucination from 65.2% → 1.6% — most “hallucinations” were actually coreference-resolution artifacts, e.g., the LLM substituted “the company” with “Volvo Group”, which the regex flagged as missing but LLM-as-judge correctly accepted).

Predicates that consistently produce OC failures or low Faithfulness extractions are candidates for removal or refinement. This is a feedback loop, not a one-shot prune.

**Wesslund et al.’s headline finding:** *automatically* induced per-document ontologies achieved **100% schema conformance** (because predicates were derived from the documents themselves), while *manually* engineered ontologies showed measurable drift across documents. Pruning is more effective when the discovery process is data-driven.

### B.3 The composite predicate-discovery workflow

A pragmatic enterprise pipeline:

```
┌──────────────────────────────────────────────────────────────┐
│  Stage 1: Sample-driven discovery                             │
│  - Sample ~100-500 representative documents from the corpus   │
│  - For each: generate up to 3 CQs (Feng et al. CQ prompt)     │
│  - Extract candidate predicates from CQs (Feng et al. RE)     │
│  - Result: ~500-2,000 candidate (predicate, description) pairs│
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Stage 2: Wikidata alignment (P4)                             │
│  - Pre-filter Wikidata to ~3,000 useful properties            │
│  - Vector-search each candidate against filtered Wikidata     │
│  - LLM-as-judge for top-1 match                               │
│  - Matched candidates → use Wikidata IRI                      │
│  - Unmatched → mint new predicate (held for further review)   │
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Stage 3: Embedding cluster + merge (P2 + P3)                 │
│  - Cluster minted predicates by description embedding         │
│  - LLM-as-judge confirms each candidate merge                 │
│  - Pick canonical name per cluster                            │
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Stage 4: Frequency + coverage filter (P1 + P5)               │
│  - Drop predicates with corpus frequency < k                  │
│  - Drop predicates with corpus coverage below threshold       │
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Stage 5: Pilot extraction + Conformance/Faithfulness (P6)    │
│  - Run candidate ontology against held-out 50-100 documents   │
│  - Measure OC and F per predicate                             │
│  - Refine: drop low-OC predicates, redefine ambiguous ones    │
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Stage 6: OWL formatting for TrustGraph                       │
│  - Convert final predicate set to OWL/Turtle                  │
│  - Wikidata-aligned predicates use wdt: namespace             │
│  - Newly-minted predicates use organization namespace         │
│  - Domain/range/cardinality from extraction statistics        │
└──────────────────────────────────────────────────────────────┘
```

**Sizing expectations:** for an enterprise corpus of 100k–1M documents, this pipeline typically produces:

- ~2,000 raw candidate predicates from CQ extraction
- ~600–800 after Wikidata alignment + cluster merging (Stage 2–3)
- ~150–300 after frequency/coverage filtering (Stage 4)
- ~50–200 after Conformance/Faithfulness review (Stage 5)

The final 50–200 predicate set lands squarely in TrustGraph’s recommended range. The journey through the funnel is what makes the result trustworthy.

### B.4 Maintenance — how to keep the predicate set from drifting

TrustGraph and ODKE+ both treat ontology evolution as a separate operational concern. Two patterns work:

**Pattern A: Periodic batch review (ODKE+ style)**

Refresh the ontology snippet *offline*, on a schedule (e.g., weekly or monthly). Between refreshes, extraction runs against the frozen snippet. A monitoring job logs the rate at which the LLM tries to use predicates outside the current snippet (these get rejected). When that rate exceeds a threshold, schedule a snippet refresh. Predicates flagged as repeatedly desired but missing become high-priority candidates for inclusion.

**Pattern B: Streaming GraphRAG-of-the-ontology (TrustGraph style)**

Store the ontology as a graph; at each extraction request, retrieve the relevant slice via vector similarity. New predicates can be added to the ontology without redeploying the extractor. This is more flexible but requires governance: an unreviewed addition can introduce drift.

In practice, hybrid: use Pattern A for production extraction (stable, predictable), and Pattern B for an *exploratory* sandbox that surfaces candidate additions for the next batch review. This is essentially TrustGraph’s recommended GraphRAG-for-discovery + Ontology-RAG-for-precision split applied to schema management itself.

-----

## Part C. Quick-Reference Cheat Sheet

|Need                                        |Pattern                                     |Source                               |
|--------------------------------------------|--------------------------------------------|-------------------------------------|
|Baseline few-shot extraction                |Static 2-shot                               |Papaluca et al. base prompt          |
|Cost-efficient quality lift                 |Dynamic KB-context retrieval (0.5-shot)     |Papaluca et al.                      |
|Best few-shot quality                       |KB-retrieved sentence-triplet pairs (5-shot)|Papaluca et al.                      |
|Production extraction with normalization    |Ontology-snippet + structured JSON          |ODKE+ Appendix A                     |
|Verification with cheap LLM-as-judge        |Binary True/False prompt                    |ODKE+ Appendix B                     |
|Auditable provenance to character offsets   |Anchor discovery + grounded extraction      |AEVS, Yang et al. 2026               |
|Predicate discovery from corpus (LLM-driven)|Competency-question pipeline                |Feng et al. 2024                     |
|Predicate discovery at web scale            |Autonomous schema induction                 |AutoSchemaKG (HKUST), Bai et al. 2025|
|Predicate canonicalization                  |Embedding cluster + LLM-as-judge            |CESI (Vashishth), Feng et al.        |
|Predicate quality measurement               |Ontology Conformance + Faithfulness         |Wesslund et al. 2026                 |
|Wikidata-aligned ontology format            |OWL/Turtle generation                       |Feng et al. 2024 Appendix C.5        |

## Sources

- Papaluca et al., *Zero- and Few-Shots Knowledge Graph Triplet Extraction with Large Language Models*, KaLLM 2024 (arXiv:2312.01954). Full prompts in Appendix A.
- Khorshidi et al., *ODKE+*, Apple, 2025 (arXiv:2509.04696). Full prompts in Appendices A and B.
- Yang et al., *Grounded Knowledge Graph Extraction via LLMs: An Anchor-Constrained Framework with Provenance Tracking*, *Computers*, 2026 (10.3390/computers15030178). Full prompts in Boxes 1–4.
- Feng, Wu & Meng, *Ontology-grounded Automatic Knowledge Graph Construction by LLM under Wikidata schema*, HI-AI@KDD 2024 (arXiv:2412.20942). Full prompts in Appendix C.
- Bai et al., *AutoSchemaKG: Autonomous Knowledge Graph Construction through Dynamic Schema Induction from Web-Scale Corpora*, 2025 (arXiv:2505.23628). Code + prompts at github.com/HKUST-KnowComp/AutoSchemaKG.
- Wesslund, Stenström, Linde & Holmberg, *LLM-based Triplet Extraction from Financial Reports*, KTH, 2026 (arXiv:2602.11886). Conformance/Faithfulness metric design.
- Vashishth, Jain & Talukdar, *CESI: Canonicalizing Open Knowledge Bases using Embeddings and Side Information*, WWW 2018. Foundational predicate canonicalization.

-----

## Part D. Making the Most of TrustGraph’s Ontology Slice (Token-Aware Coverage Patterns)

The structural problem with vanilla Ontology RAG: a single vector-similarity retrieval over the ontology, conditioned only on the document chunk, returns a slice that’s *centered on the chunk’s surface vocabulary* but routinely misses (a) predicates whose names don’t appear in the chunk, (b) inverse relations, and (c) predicates that connect entity types that *are* in the chunk but whose connecting relation isn’t lexically obvious.

A worked example. A chunk reads: *“Acme acquired Initech in 2019 for $2B; Acme’s CFO Sarah Chen led the deal.”* Vanilla slice retrieval fires on “acquired” and surfaces `acquirer`, `acquiree`, `acquisition_date`, `acquisition_price`. But the chunk also supports `subsidiaryOf` (the inverse), `keyPerson`, `chiefFinancialOfficer`, `participant`, `monetary_amount`, `fiscal_year`. Single-pass slicing misses about half of the licit predicates. The LLM extractor either drops those facts or invents close-but-wrong predicate names — exactly the failure you’re describing.

Six techniques get you from “narrow slice” to “complete-enough slice” without blowing the token budget. Use them in combinations.

### D.1 HyDE for ontology slicing — the single highest-leverage fix

Standard ontology slicing embeds the *chunk text* and matches against predicate descriptions. There’s an asymmetry: chunks are dense factual statements, predicate descriptions are abstract definitions. Cosine similarity in that asymmetry is weak.

**Hypothetical Document Embeddings (HyDE) flips the asymmetry:** before retrieval, ask a small LLM to write a *hypothetical predicate description* that would be relevant to this chunk. Embed *that* and search.

Concretely:

```
Step 1 (pre-retrieval): mini-LLM call
  Prompt: "List 5–10 ontology predicate descriptions
           that would be useful for extracting facts
           from this passage. Do not invent predicate
           names; describe relations in natural language.
           Passage: {chunk}"
  Output: free-text relation descriptions

Step 2: embed the hypothetical descriptions

Step 3: vector-search the ontology against those embeddings
        (union the top-K from each), de-duplicate
```

The trick works because predicate descriptions in the ontology look like the LLM-generated descriptions, not like source text. The embedding spaces actually align.

**Practical note (from the HyDE literature):** hypothetical generation with a small LLM (Gemma-1B-class) is sufficient and adds 25–60% latency over plain retrieval. For a one-time slice generation per chunk, that’s negligible against the cost of the main extractor call. Don’t use a full-size model for HyDE — it’s wasted spend.

**Caveat:** in well-specified, fact-bound domains the hypothetical descriptions can drift. Mitigation: use it as a *complement* to direct chunk-text retrieval (D.2), not a replacement.

### D.2 Multi-query / multi-view retrieval — union over orthogonal views

A single embedding query is one perspective. Generate 3–5 *orthogonal* queries from the same chunk and union the results. Each view captures a different facet.

Recommended view set for ontology slicing:

|View               |What you embed                                            |What it recovers                                     |
|-------------------|----------------------------------------------------------|-----------------------------------------------------|
|Surface            |The raw chunk text                                        |Predicates whose names appear in the text            |
|Hypothetical (HyDE)|LLM-generated relation descriptions                       |Predicates whose names *don’t* appear                |
|Entity-typed       |“Predicates valid between {type_A} and {type_B}” templates|Type-compatible predicates regardless of surface form|
|Inverse            |The chunk reformulated with passive/inverse phrasing      |Inverse-relation predicates                          |
|Domain-question    |LLM-generated competency questions for the chunk          |CQ-style predicates (Feng et al.’s pattern)          |

Run all five against the ontology vector index (one each), take top-K from each, union, de-duplicate, and rank by *number of views that retrieved each predicate* (a predicate that appears in 3/5 views is more confidently relevant than one that appears in 1/5).

Cost: 4–5 small-LLM calls + 5 vector searches per chunk. Latency dominates only if you don’t run them in parallel.

### D.3 Two-stage extract-then-canonicalize (“open then refine”)

This is the **Wikontic** pattern (Pivovarov et al., EACL 2026, also in the December 2025 arXiv paper at 2512.00590), and it’s the architectural solution to the slice problem rather than a retrieval fix.

The insight: don’t make the slice big enough to constrain extraction. Instead, **don’t constrain the first extraction at all**, then refine against the ontology in a second pass.

```
Stage 1: Open extraction
   - Prompt the extractor with the chunk and NO ontology slice
   - Output candidate (subject, raw_relation, object) triplets
   - Allow free-text relation phrases

Stage 2: Per-triplet ontology refinement
   - For each candidate, retrieve a TARGETED ontology slice:
     * candidate types for subject and object (from raw text)
     * predicates whose domain/range is compatible with those types
     * predicates whose label is semantically close to raw_relation
   - Prompt the LLM: "Pick the best matching predicate from
     this list, or reject the triplet if none fits"
   - The slice is small (5–20 candidates) but precisely targeted

Stage 3: Type and entity normalization (Wikontic adds this)
   - Re-rank candidate predicates using domain/range type evidence
   - Validate against ontology constraints
   - Drop or correct violations
```

**Why this beats single-pass Ontology RAG:** the open extraction step has no token budget pressure (it sees the chunk only, not the ontology). The refinement step has all three signals — entity types, raw relation phrase, ontology constraints — available simultaneously, and only operates on a tiny per-triplet slice that easily fits in context.

**Token-economic numbers from Wikontic:** the full pipeline uses **<1,000 output tokens per chunk** for KG construction — about 3× fewer than AriGraph and less than 1/20 of Microsoft GraphRAG. The two-stage architecture is the reason.

The two-step KGC paper (Mihalcea et al., TextGraphs 2024, also instantiated in `aclanthology.org/2024.textgraphs-1.5.pdf`) implements the same pattern with explicit Wikidata canonicalization at Stage 2.

**This is the pattern I’d most strongly recommend you adopt** if your current TrustGraph notebook is hitting the slice-coverage wall. It also plays nicely with TrustGraph’s PROV-O storage, because Stage 1’s output can be stored as draft triples and Stage 2’s output as refined triples — and the lineage is queryable.

### D.4 Hierarchical slice expansion — rdfs:subClassOf and subPropertyOf

A predicate retrieved by vector similarity comes with a free coverage bonus: **its parent and child predicates in the OWL hierarchy are almost always also relevant.** Most TrustGraph notebooks ignore this.

After your initial vector retrieval returns predicates `P = {p_1, p_2, ...}`, expand:

```
P_expanded = P ∪ {parents of each p ∈ P}
              ∪ {children of each p ∈ P up to depth d}
              ∪ {inverse predicates of each p ∈ P, if defined}
              ∪ {sub-properties of each p ∈ P}
```

Same for classes: if `Person` is in the slice, include `subClassOf` ancestors (`Agent`, `Entity`) and direct subclasses (`Politician`, `Athlete`, `Scientist`) up to a configurable depth.

Cost: free for query latency (just a SPARQL traversal on the ontology graph), and adds maybe 10–30% to slice token size — but recovers the predicates the LLM was about to mint as new ones.

In Turtle this is one query:

```sparql
SELECT ?p WHERE {
  VALUES ?seed { wdt:acquirer wdt:acquiree }
  { ?seed rdfs:subPropertyOf* ?p . }
  UNION { ?p rdfs:subPropertyOf* ?seed . }
  UNION { ?seed owl:inverseOf ?p . }
}
```

### D.5 Token-efficient ontology serialization

The default Turtle serialization of an OWL ontology is verbose. For the same schema content, you can compress 3–5× with no information loss. Three formats, in increasing density:

**Format 1: Turtle (baseline, ~100% tokens)**

```turtle
wdt:acquirer a wikibase:Property ;
    rdfs:label "acquirer" ;
    schema:description "the acquiring company in a corporate acquisition" ;
    rdfs:domain wd:Q4830453 ;  # business
    rdfs:range wd:Q4830453 ;
    wikibase:propertyType wikibase:WikibaseItem .
```

**Format 2: Compact bullet (~40% tokens)**

```
- acquirer: the acquiring company in a corporate acquisition
  domain: Business; range: Business; type: Item
```

**Format 3: ODKE+ snippet style (~25% tokens)**

```
acquirer: the acquiring company in an acquisition,
    domain: Business, range: Business
```

ODKE+ explicitly designed its snippet format to be “token-optimized” — the per-type snippet is a curated, textualized schema fragment refreshed periodically. Format 3 is what they ship. The information loss vs. Turtle is essentially zero for extraction purposes (the LLM doesn’t need RDF syntax; it needs to know the predicate name, its meaning, and its domain/range).

**Other concrete savings:**

- Strip namespace prefixes from predicate names in the prompt (`acquirer` not `wdt:acquirer`); reattach them in output post-processing.
- Drop `xsd:string` declarations on properties whose range is obviously a literal.
- Collapse multi-line domain/range lists into comma-separated single lines.
- Skip `rdfs:label` when it’s a redundant lowercased version of the IRI fragment.
- Skip `owl:` and `rdfs:` predicates that don’t constrain extraction (provenance metadata, version info).

I’d budget **15–25 tokens per predicate in the slice**, which means a 200-token-budget slice carries 8–13 candidate predicates — that’s where the slice starts feeling thin. Compressing serialization gets you to 30–50 candidates in the same budget.

### D.6 Caching strategies — amortize the slice cost across chunks

Two caches matter, and most notebooks miss both:

**Cache 1: per-entity-type ontology snippets (ODKE+ archetype)**

Compute the slice **once per entity type**, offline, and cache. At extraction time, look up `slice[type]` rather than retrieving fresh. ODKE+’s production system refreshes weekly. The slice is *richer* than per-chunk retrieval would produce because you can run a more thorough offline analysis (frequency-ranked predicates, qualifier enrichment, normalization config) without per-call latency pressure.

**Workflow:**

```
Offline (weekly):
  for each entity_type in ontology:
      candidate_predicates = predicates whose domain includes entity_type
      ranked = rank_by_frequency_in_KG(candidate_predicates)
      enriched = add_descriptions_qualifiers_units(ranked)
      slice[entity_type] = serialize_compact(enriched, budget=300_tokens)
  
  persist slice to disk

Online (per chunk):
  detected_types = type_classifier(chunk)
  active_slice = union(slice[t] for t in detected_types)
  call_extractor(chunk, active_slice)
```

The ODKE+ paper’s Table 1 shows this approach handling **195 predicates** across all entity types without ever putting the full ontology into a prompt.

**Cache 2: chunk-similarity slice cache**

Many of your chunks are textually similar (especially within one document). Cache the slice retrieval result keyed by chunk-embedding hash + threshold. If a new chunk’s embedding is within ε of a cached chunk, reuse the slice. Typical hit rates on enterprise document corpora are 30–60%. Pure win on cost; no quality impact.

### D.7 Token-budget allocation table (the cheat sheet)

For a typical 8K-context extraction call, here’s a defensible budget:

|Section                    |Token budget|Notes                                            |
|---------------------------|------------|-------------------------------------------------|
|System / instructions      |250         |Tighten ruthlessly; ODKE+’s prompt is ~150 tokens|
|Ontology slice (compressed)|600–1,200   |25–50 predicates at Format 3 density             |
|Retrieved few-shot examples|800–1,500   |5 sentence-triplet pairs (Papaluca’s optimum)    |
|Source chunk               |1,500–3,000 |The actual content                               |
|Output JSON                |1,000–1,500 |Reserve generation budget                        |
|Slack / safety             |500         |Tokenizer variance, prompt edits                 |

**Common over-spending you can fix immediately:**

- Slice is 2,500+ tokens because you retrieved with `top_k=50` on Turtle-serialized predicates: switch to Format 3 + `top_k=25`, save ~1,500 tokens.
- Few-shot examples are full document chunks: switch to short 1–2 sentence snippets per example, save 500–1,000 tokens.
- System prompt restates the JSON schema verbatim three times: state once, save 200–400 tokens.
- Source chunk is a 4,000-token document: split at paragraph boundaries; extract per paragraph; save context budget for slice and examples.

### D.8 The composite TrustGraph-compatible strategy

Putting it together for your specific case (TrustGraph + token-aware extraction):

```
┌──────────────────────────────────────────────────────────────┐
│  Phase 0 (offline, once per ontology refresh)                 │
│  - For each entity type T in the OWL ontology:                │
│      slice[T] = compact_serialization(                        │
│          predicates_with_domain_or_range(T),                  │
│          format=ODKE_style,                                   │
│          budget=300 tokens                                    │
│      )                                                        │
│  - Cache to disk; reload at startup                           │
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Phase 1 (per chunk): detect entity types                     │
│  - Run a small classifier or NER + type-linker on the chunk   │
│  - Produce types[chunk] = {Person, Organization, Date, ...}   │
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Phase 2 (per chunk): assemble the slice                      │
│  - active_slice = ⋃ slice[t] for t in types[chunk]            │
│  - Add HyDE expansion: small-LLM call to generate             │
│    hypothetical predicate descriptions; vector-search         │
│    ontology; union top-K into active_slice                    │
│  - Apply hierarchical expansion: include parents/children     │
│    and inverse predicates of any retrieved predicate          │
│  - Compress to Format 3 serialization                         │
│  - Truncate to budget if needed (drop lowest-frequency)       │
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Phase 3 (per chunk): open extraction                         │
│  - Call extractor with chunk + active_slice                   │
│  - Allow free-text relation phrases (don't force matching)    │
│  - Output candidate (subject, raw_relation, object) triples   │
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Phase 4 (per triple): targeted refinement                    │
│  - Per-triple, retrieve the smallest possible slice:          │
│      candidates = predicates(domain ⊇ subj_type)              │
│                 ∩ predicates(range ⊇ obj_type)                │
│                 ∩ vector_topK(raw_relation, K=10)             │
│  - LLM-as-judge: "best match in candidates, or REJECT"        │
│  - Result: canonicalized triple OR rejected                   │
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Phase 5: verification (ODKE+ Grounder)                       │
│  - Per accepted triple: True/False supported by chunk?        │
│  - Drop False                                                  │
└──────────────────────────────────────────────────────────────┘
                              ▼
┌──────────────────────────────────────────────────────────────┐
│  Phase 6: store in TrustGraph                                 │
│  - Default graph: facts                                        │
│  - urn:graph:source: PROV-O lineage (chunk hash, model+prompt │
│    hash, timestamp, slice version)                            │
└──────────────────────────────────────────────────────────────┘
```

**Why this avoids your slice-coverage problem:**

1. The pre-cached per-type slice (Phase 0) is *much richer* than what per-chunk retrieval can produce because it ran offline without latency pressure. ODKE+ packs 195 predicates this way.
1. The HyDE expansion (Phase 2) catches predicates whose names don’t appear in the chunk’s surface text — the most common slicing miss.
1. Hierarchical expansion (Phase 2) catches inverse relations and sibling/parent predicates for free.
1. The two-stage open-then-refine architecture (Phases 3 + 4) means even if your assembled slice is *still* incomplete, the refinement step has the entire ontology available for per-triple lookup with negligible additional cost — because you’re only matching one raw relation against a small candidate set, not asking the LLM to scan the full ontology.
1. Compact serialization (Format 3) lets you fit 30–50 predicates in the slice budget instead of 8–13.

### D.9 Diagnostic checklist for an under-performing slice

When extractions are missing predicates, ask in this order:

1. **Is the slice format Turtle/RDF/JSON-LD?** Switch to compact bullets (D.5). Expect to fit 2–3× more predicates in the same budget.
1. **Is the retrieval purely chunk-text → predicate-description cosine?** Add HyDE expansion (D.1). Single highest-leverage change.
1. **Are inverse predicates in the slice?** Add hierarchical expansion (D.4).
1. **Is the slice retrieved per-chunk every time?** Move to per-entity-type pre-cached slices (D.6, Cache 1).
1. **Are you trying to do extraction in one constrained pass?** Switch to open-then-refine (D.3). This is the architectural fix.
1. **Are you measuring which predicates were *almost* extracted but renamed?** Log the rejected raw_relation phrases from Phase 4. These are the predicates the LLM thinks should exist; if many cluster around the same canonical relation, your ontology is genuinely missing it (Pattern A maintenance from Section B.4).

### D.10 Sources for this section

- Khorshidi et al., *ODKE+*, Apple, 2025 (arXiv:2509.04696). Per-entity-type ontology snippet generation; production token-economic patterns.
- Pivovarov et al., *Wikontic: Constructing Wikidata-Aligned, Ontology-Aware Knowledge Graphs with Large Language Models*, 2025 (arXiv:2512.00590). Two-stage open-then-refine pattern; <1,000 output tokens per chunk.
- Two-Step Knowledge Extraction Pipeline with Ontology-Based KG Refinement, TextGraphs 2024 (aclanthology.org/2024.textgraphs-1.5). Explicit Wikidata canonicalization at Stage 2.
- Gao et al., *Precise Zero-Shot Dense Retrieval without Relevance Labels* (HyDE), 2022. The original HyDE paper.
- TrustGraph documentation: *Ontology RAG: Schema-Driven Knowledge Extraction*. The slice-retrieval mechanism this section extends.
- LLMLingua-2 (Pan et al., 2024) and CompactPrompt (BNY, 2025). Prompt compression literature; useful if you’re still over-budget after applying D.5.

-----

## Part E. Azure Synapse vs. The Rest of the Azure Stack for This Workload

Synapse will run a hybrid TrustGraph/ODKE+ pipeline. The question is whether it should. Short answer: **Synapse Spark notebooks work fine for the offline ETL and predicate-discovery batch jobs, but Synapse is the wrong centerpiece for the LLM extraction loop, and Synapse itself is now in maintenance mode.** Below is the assessment, then a target architecture, then the migration path.

### E.1 Why Synapse is awkward for this specific workload

Five real frictions, in order of how often they bite:

**1. Synapse is in maintenance mode; net-new investment is in Microsoft Fabric.** Microsoft has not formally deprecated the Synapse workspace, but the strategic direction is unambiguous. Synapse Data Explorer (Preview) was retired October 7, 2025. Synapse Link for Cosmos DB is no longer supported for new projects (use Cosmos DB Mirroring for Fabric). The “Cloud-Scale Analytics” reference architecture that uses Synapse is marked deprecated and slated for deletion April 2026. Microsoft has shipped a Synapse-Spark-to-Fabric migration assistant in public preview, plus pipeline and dedicated-SQL-pool migration assistants. Fabric reportedly hit a $2B+ annual revenue run rate at 60% YoY growth and is the platform Microsoft is actually investing in. Existing Synapse work continues to run, but new analytics projects, especially AI-heavy ones, should target Fabric or Foundry.

**2. The orchestration model is ETL-first, not LLM-loop-first.** Synapse Pipelines and notebook-driven Spark jobs are designed for batch data movement. Your workload — chunk a document → generate hypothetical predicate descriptions → vector-search ontology → call extractor → call grounder → call refiner → write triples — is a stateful, multi-step, retry-heavy LLM loop with provenance metadata accumulating at every hop. You can build it in Synapse notebooks, but you will be hand-rolling features (retries, evals, prompt versioning, model-router fallback, response caching, structured-output validation) that Microsoft Foundry and Prompt Flow provide as primitives. The result is more glue code, less governance, and weaker observability into prompt-level behavior.

**3. No native RDF/OWL/SPARQL layer in Azure.** This is the hard architectural mismatch with TrustGraph. TrustGraph’s whole value prop is RDF named graphs, OWL ontologies, PROV-O lineage, and SPARQL queries that traverse facts and provenance through one query language. The Azure-native graph options are property-graph (LPG) only:

- **Cosmos DB for Apache Gremlin** — fully-managed property graph, Gremlin/TinkerPop. No RDF, no SPARQL, no OWL, no named graphs, no PROV-O. To get RDF semantics you need a third-party Sail adapter, and that’s a custom build.
- **Microsoft Fabric Graph (preview, GA progressing)** — labeled property graph with GQL (ISO/IEC 39075). Microsoft’s current docs are explicit: *“graph doesn’t support RDF. If your use case requires semantic web standards, semantic web ontologies, or global data integration, consider other platforms that support RDF.”*

If TrustGraph’s PROV-O-in-named-graphs pattern is non-negotiable, you need an RDF triple store. That means either running an OSS triple store (Apache Jena/Fuseki, RDF4J, Blazegraph) on AKS or Azure VMs, or using a managed third party (Stardog, GraphDB, AnzoGraph, Neptune-via-private-link). Microsoft does not ship a first-party RDF service. Plan accordingly.

**4. Synapse Spark pool startup latency hurts iterative LLM development.** Cold start on a Synapse Spark pool is on the order of 2–5 minutes. When you’re iterating on a prompt, that is brutal. Fabric Notebooks have substantially faster session reuse and “starter pools.” For exploratory work — exactly where a hybrid TrustGraph/ODKE+ pipeline lives most of the time — the Synapse experience is meaningfully worse than the alternatives.

**5. Synapse’s CI/CD story for prompts and evals is weak.** Triplet extraction quality is dominated by prompt and ontology-snippet quality. You need a way to track prompt versions, run regression evals on a held-out triple set, and gate deploys on F1/precision thresholds. Foundry has built-in evaluation flows (groundedness-with-tool-context, multilingual graders, tagging) and prompt-flow versioning. Synapse has notebook git integration and pipeline parameters. The latter doesn’t replace the former — you’d be reinventing eval infrastructure that already exists one product over.

**Where Synapse is fine to keep using:**

- The offline corpus ETL: PDF → chunked text → Delta Lake. Spark scales for this and Delta is the right format.
- The Phase 0 offline ontology-snippet generation (per-entity-type, weekly-refreshed). It’s a straightforward Spark batch job and you don’t need anything fancier.
- Predicate-discovery batch jobs (CESI clustering, embedding-based merge, frequency thresholding). Spark + sentence-transformers via UDFs works.
- The corroboration/scoring stage if you’re using H2O AutoML, since that’s a batch ML job over already-extracted triples.

### E.2 Recommended target architecture (Azure-native, 2026)

The clean separation: keep Spark for the data plane, move the LLM loop to Foundry, store triples and provenance in a real RDF store, surface the graph through a serving layer.

```
┌───────────────────────────────────────────────────────────────────────┐
│  Data plane: Microsoft Fabric (or Synapse Spark in maintenance)        │
│  ─────────────────────────────                                        │
│  - OneLake / ADLS Gen2: raw documents                                  │
│  - Fabric Notebooks (Spark): chunking, deduplication, freshness logic │
│  - Delta Lake tables: chunks, embeddings, triples, provenance          │
│  - Eventstreams: streaming ingestion if applicable                     │
└───────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌───────────────────────────────────────────────────────────────────────┐
│  AI plane: Microsoft Foundry (formerly Azure AI Foundry)               │
│  ─────────────────────────────                                        │
│  - Foundry Project: hosts the agents, prompt flows, evaluations       │
│  - Model deployments: Azure OpenAI (GPT-4.x, GPT-5 family)             │
│      + Llama / Mistral / Phi for cheap grounder and HyDE roles         │
│  - Prompt Flow: orchestrates the multi-step extraction pipeline        │
│  - Foundry Agents: anchor discovery, extractor, grounder, refiner      │
│  - Evaluation Service: F1 / OC / Faithfulness regression on held-out  │
│  - Application Insights: prompt-level observability, latency, cost    │
│  - Content Safety + responsible AI: built-in                           │
└───────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌───────────────────────────────────────────────────────────────────────┐
│  Retrieval plane                                                       │
│  ─────────────────                                                    │
│  - Azure AI Search: vector index for documents AND for ontology        │
│      (predicate descriptions, class definitions)                       │
│  - Hybrid search (BM25 + vector + semantic ranker) for slice retrieval │
└───────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌───────────────────────────────────────────────────────────────────────┐
│  Graph plane (this is where you have to choose)                        │
│  ────────────────────────────────────────────                         │
│  Option A — RDF/SPARQL (TrustGraph-native):                            │
│    - Apache Jena Fuseki on AKS or Azure VMs                            │
│      OR Stardog / GraphDB (managed Azure offers via marketplace)      │
│      OR self-host Blazegraph / RDF4J                                   │
│    - Named graphs: default | urn:graph:source | urn:graph:retrieval    │
│    - SPARQL endpoint exposed via Azure API Management                  │
│                                                                         │
│  Option B — LPG (compromise: lose RDF, gain Azure-native ops):         │
│    - Microsoft Fabric Graph (LPG, GQL)                                 │
│    - OR Cosmos DB for Gremlin                                          │
│    - Provenance modeled as edge properties or reified nodes            │
│                                                                         │
│  Option C — Hybrid (recommended for serious enterprise):               │
│    - RDF triple store as system of record                              │
│    - Materialize a property-graph projection in Fabric Graph or        │
│      Cosmos Gremlin for BI / multi-hop traversal performance           │
└───────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌───────────────────────────────────────────────────────────────────────┐
│  Governance & operations (cuts across)                                 │
│  ─────────────────────────────────────                                │
│  - Microsoft Purview: data lineage, sensitivity labels, classification │
│  - Azure Key Vault: model keys, RDF endpoint creds                     │
│  - Application Insights / Log Analytics: end-to-end traces             │
│  - Azure DevOps or GitHub Actions: prompt + ontology versioning        │
│  - Microsoft Entra ID: RBAC across Foundry, Fabric, Search, AKS        │
└───────────────────────────────────────────────────────────────────────┘
```

### E.3 What goes where, by pipeline stage

Mapping each stage of the hybrid TrustGraph/ODKE+ pipeline (as defined in earlier parts) to Azure services:

|Pipeline stage                                       |Recommended service                                                    |Why                                                                                                          |
|-----------------------------------------------------|-----------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------|
|Document ingest, chunking, freshness detection       |Fabric Notebooks (Spark) on OneLake                                    |Spark is genuinely good at this; Delta gives you ACID tables for chunk/embedding state                       |
|Embedding generation (chunks + ontology)             |Foundry deployment of embedding model + Fabric Spark UDFs              |Use Foundry endpoint for governance; call from Spark for batch throughput                                    |
|Vector indices (chunks, ontology)                    |Azure AI Search (hybrid: BM25 + vector + semantic ranker)              |Native Azure, integrates cleanly with Foundry agents, supports the multi-view retrieval pattern from Part D.2|
|Per-entity-type ontology snippet generation (offline)|Fabric Notebook batch job, weekly schedule                             |One-shot per entity type; Spark fine; output snippets to OneLake JSON                                        |
|HyDE expansion (per chunk)                           |Foundry small-model agent (Phi or Llama)                               |Cheap, low-latency, governed; small model is the right call here                                             |
|Anchor discovery                                     |Foundry agent with structured output + JSON schema                     |Foundry’s structured-output mode forces valid JSON; cheaper than building schema validation manually         |
|Open extraction (Stage 1 of Wikontic-style 2-pass)   |Foundry agent on Azure OpenAI GPT-4.x or GPT-5                         |Capability-bound; want the strongest model here                                                              |
|Targeted refinement (Stage 2)                        |Foundry agent with smaller model + retrieved candidate slice           |Refinement is a constrained classification task; small model suffices                                        |
|Grounder verification                                |Foundry agent on small fast model                                      |ODKE+ explicitly uses a “lightweight” model for the True/False judge                                         |
|Restoration matching (deterministic)                 |Spark UDF or AKS microservice                                          |No LLM; just fuzzy matching + position checks                                                                |
|Corroboration / scoring                              |Fabric Spark + H2O AutoML or scikit-learn                              |Batch ML over already-extracted triples                                                                      |
|Triple store (RDF, named graphs, PROV-O)             |Apache Jena Fuseki on AKS, OR Stardog (Azure Marketplace)              |No first-party Azure RDF service; this is the hard architectural choice                                      |
|Property-graph projection (optional)                 |Fabric Graph (LPG, GQL)                                                |If you need fast multi-hop traversal for BI                                                                  |
|Eval set + regression testing                        |Foundry Evaluation Service                                             |Built-in groundedness, custom graders, tagging                                                               |
|Audit triples / human-in-the-loop QA                 |Power BI on Fabric, fed from triple store via SPARQL + Lakehouse mirror|The ODKE+ “weekly 2,000-triple audit” pattern                                                                |
|End-to-end observability                             |Application Insights + Log Analytics                                   |Foundry emits traces natively                                                                                |
|Prompt + ontology versioning                         |Azure DevOps / GitHub + Foundry Prompt Flow versions                   |Treat prompts as code                                                                                        |

### E.4 If you can’t move off Synapse right now (interim mitigations)

You probably can’t migrate the whole stack in a single sprint. Six things that materially improve the Synapse experience for this specific workload:

1. **Stop running LLM calls inside Spark UDFs.** It works, but you lose retry semantics, prompt observability, and per-call cost attribution. Move LLM calls behind a thin Foundry agent or Azure Function and let Spark hand off chunks via a queue (Service Bus or Event Hubs). The Spark job becomes a job orchestrator, not the LLM client.
1. **Use Azure AI Search for the ontology vector index, not in-memory FAISS in a notebook.** This decouples your slice retrieval from notebook lifecycles, lets you reuse the same index across multiple notebook runs and across Foundry agents later, and gives you hybrid BM25+vector retrieval out of the box (which improves slice coverage on its own; see Part D.2).
1. **Split the offline pre-cache from the online extraction.** Per-entity-type ontology snippets (Part D.6 / ODKE+ pattern) belong in a weekly Synapse Pipeline batch job that writes JSON to ADLS Gen2. The online extraction notebook just reads them. Don’t recompute slices per chunk during interactive iteration.
1. **Use Azure OpenAI through a private endpoint, not direct API keys in the notebook.** Keys in notebooks leak through git, through cell outputs, through cluster logs. Private endpoint + managed identity is the only defensible pattern, and it’s the same pattern Foundry will require when you migrate.
1. **Persist intermediate state to Delta tables between stages.** Anchor discovery output → Delta. Open-extraction output → Delta. Refinement output → Delta. Grounder verdicts → Delta. This is what makes failed runs resumable and what gives you a real lineage record before you have PROV-O storage. It also lets you re-run any stage in isolation, which you will need constantly while iterating.
1. **Don’t use Cosmos DB Gremlin as a temporary triple store.** It is property-graph; the impedance mismatch with TrustGraph’s RDF/OWL semantics will compound. If you need *something* graph-shaped right now, run Apache Jena Fuseki in a single AKS pod or even a Container Instance. It’s not production-grade at scale but it preserves the data model so when you migrate to a real triple store, no data conversion is needed.

### E.5 Migration path, in priority order

If you want to systematically move toward the target architecture, this is the order with the best risk/reward:

1. **First: stand up Microsoft Foundry alongside Synapse.** Don’t migrate yet. Run a single extraction stage (the Grounder is a good candidate — small, isolated, easy to A/B) as a Foundry agent and call it from your Synapse notebook. Validate that prompt versioning, evaluation, and observability are concretely better. This takes a week and gives you a real comparison.
1. **Second: move ontology vector indexing to Azure AI Search.** This is non-disruptive — your notebook code calls Search via REST instead of FAISS in-process — and you’ll keep using AI Search regardless of where you land. It also unlocks the hybrid retrieval that improves Part D.2 results.
1. **Third: stand up an RDF triple store (Jena Fuseki on AKS is simplest) and write triples to it from Synapse via SPARQL Update.** This is the architecture-level decision and the one that has no shortcut. Either you commit to RDF and accept the operational overhead of running Jena/Stardog/GraphDB, or you accept LPG and accept that you’re departing from TrustGraph’s PROV-O patterns. There is no Azure-native middle ground in 2026.
1. **Fourth: move the LLM extraction loop to Foundry Prompt Flow.** Now that the Grounder is already there, port anchor discovery, extractor, and refinement. Foundry’s structured-output and evaluation primitives pay off here.
1. **Fifth: migrate Spark notebooks from Synapse to Fabric using the migration assistant** (public preview). Spark code largely ports as-is; pools and environments map; lake databases get OneLake shortcuts. Data does not move. This is mechanical at this point because the LLM loop has already left Synapse.
1. **Sixth (optional): add a Fabric Graph LPG projection** for BI and multi-hop traversal performance. The RDF triple store remains the system of record; Fabric Graph is a derived view kept in sync via a Spark job.

### E.6 The honest summary

If you’re early in the project, **don’t anchor on Synapse**. Build it on Foundry + Fabric + AI Search + a real RDF store from day one. Microsoft is telling you very clearly which way the ecosystem is moving.

If you’re already invested in Synapse and have working notebooks, **the highest-leverage interim moves are: (a) get LLM calls out of Spark UDFs and into Foundry-hosted agents, (b) put the ontology vector index in Azure AI Search, and (c) commit to a real RDF triple store rather than improvising with property-graph stores.** The rest of the migration can happen incrementally over months without breaking the working pipeline.

Either way, **the property-graph-vs-RDF decision is the one that matters most**, because it’s the only one that determines whether you can faithfully implement TrustGraph’s PROV-O-in-named-graphs pattern. Microsoft’s Azure-native graph services are LPG-only as of early 2026, and Microsoft’s own documentation now explicitly directs RDF use cases off-platform. That’s the structural fact you have to design around.

### E.7 Sources for this section

- Microsoft Fabric Blog, *From Azure Synapse and Azure Data Factory to Microsoft Fabric: The Next-Gen Analytics Leap*, March 2026. Migration assistants for Spark, pipelines, dedicated SQL pools.
- Microsoft Q&A, *Do we have any indication that Azure Synapse Analytics might be discontinued?*, March 2026. Confirms strategic shift, lists specific deprecations.
- Microsoft Learn, *Migrate from Azure Synapse Data Explorer to Fabric (preview)*. Synapse Data Explorer Preview retired October 2025.
- Microsoft Learn, *Labeled Property Graph (LPG)* — Microsoft Fabric Graph documentation. Explicit statement: “graph doesn’t support RDF.”
- Microsoft Learn, *Azure Cosmos DB for Apache Gremlin*. Property-graph-only; OLAP scenarios redirected to Fabric Graph.
- Microsoft Foundry Blog, *What’s new in Microsoft Foundry, Dec 2025 & Jan 2026*. Foundry rebrand, Prompt Flow, agents, evaluation service, structured outputs.
- Microsoft Foundry Blog, *What’s new in Azure AI Foundry, September 2025*. Retrieval service, evaluation graders, structured outputs.
- Microsoft Learn, *Prompt flow in Microsoft Foundry portal*. Orchestration primitives for LLM pipelines.

-----

## Part F. How Azure AI Search Fits Into This Pipeline

Azure AI Search shows up twice in the architecture from Part E, doing **two structurally different jobs**. This is the most common point of confusion, and it’s worth pulling apart explicitly because the indices, the schemas, and the query patterns are different even though it’s the same product.

The two roles:

1. **Ontology index** — vector + lexical index over predicate descriptions and class definitions. Used to retrieve the per-chunk ontology slice (Part D). This is the role that solves your “slice is too narrow” problem.
1. **Document/chunk index** — vector + lexical index over the source corpus. Used to retrieve few-shot examples (Part A.2/A.3) and, in some pipelines, to support entity disambiguation against past extractions.

A single Azure AI Search service can host both indices. Same billing, same auth, same observability. But they are *separate indices* with separate schemas, separate refresh schedules, and separate query patterns. Don’t try to unify them.

### F.1 What Azure AI Search actually is, in one paragraph

Azure AI Search is a managed search-as-a-service that combines three retrieval primitives in one product: **BM25 lexical search** (Lucene-based inverted index, exact-match-friendly), **vector search** (HNSW or exhaustive KNN over embeddings), and a **transformer-based semantic reranker** (re-scores top-50 results from L1 using cross-attention). Hybrid queries run BM25 and vector searches in parallel and merge results via **Reciprocal Rank Fusion (RRF)**. The semantic ranker is then optionally applied to re-rank the top 50 of the merged set. As of the 2025-11-01 preview, an **agentic retrieval** mode automatically decomposes a complex query into sub-queries, runs each as a hybrid query, semantically re-ranks each, and merges. All of this is exposed via REST and SDKs (Python, .NET, JS, Java, Go), with Entra ID auth, private endpoints, and Application Insights integration.

For your workload, the relevant primitives are: hybrid (BM25 + vector + RRF), semantic ranker, multi-vector indices (you can store multiple vector fields per document with different embedding models), filters that combine cleanly with vector search, and the field-level retrievable/searchable/filterable controls that let you decide what gets returned vs. what gets searched.

### F.2 Role 1: The ontology index (the one that fixes your slice problem)

This is the index that directly addresses the failure mode described in Part D: vanilla TrustGraph ontology RAG embeds the chunk and matches against a single predicate-description vector. Recall is bad because the embedding spaces are asymmetric and a single view is brittle.

Azure AI Search lets you index each predicate (and each class) as a *document* with **multiple vector fields and rich text fields**. Hybrid retrieval over that index, combined with the multi-view query pattern from D.2, is what gives you a complete-enough slice.

#### Index schema

```
ontology-predicates index
├─ id                   : string (key, e.g. "wdt:acquirer")
├─ namespace            : string (filterable, e.g. "wdt", "myorg")
├─ canonical_name       : string (searchable, retrievable)
├─ aliases              : Collection(string) (searchable)
├─ description          : string (searchable, retrievable)
├─ description_vector   : Collection(float) (vector, dim=1536, HNSW)
├─ usage_phrases_vector : Collection(float) (vector, dim=1536, HNSW)
├─ domain_classes       : Collection(string) (filterable, e.g. ["Person", "Organization"])
├─ range_classes        : Collection(string) (filterable)
├─ inverse_of           : string (retrievable)
├─ subproperty_of       : Collection(string) (filterable)
├─ qualifiers           : Collection(string) (retrievable)
├─ frequency_in_kg      : int (filterable, sortable)
├─ normalization_unit   : string (retrievable)
├─ slice_serialization  : string (retrievable, the Format-3 compact form from D.5)
└─ updated_at           : DateTimeOffset (filterable)
```

A parallel `ontology-classes` index has a similar shape for OWL classes (label, description, parents, children, instance count).

**Two vector fields per document is intentional.** `description_vector` embeds the formal definition (“Property relating an organism to its date of birth”). `usage_phrases_vector` embeds a curated set of natural-language phrases that surface this predicate (“was born in”, “born on”, “date of birth”). Different chunks match better against different fields. A hybrid query targeting both vector fields lets RRF merge whichever is stronger for the current chunk.

The `domain_classes` and `range_classes` filters are what enable the targeted-refinement step from Part D.3 (Wikontic-style stage 2): given that the subject is typed as `Organization` and object as `Person`, restrict the candidate predicates to those whose domain includes `Organization` and range includes `Person`. That’s a pre-filter on the search request and dramatically tightens the candidate set.

#### The query pattern that actually solves the slice problem

For each chunk, run the multi-view retrieval from D.2 as **multiple hybrid queries against the ontology index**, then union and rank by view-agreement. Concretely:

```python
# View 1: surface text of the chunk
results_surface = search_client.search(
    search_text=chunk.text,                       # BM25 over canonical_name + aliases + description
    vector_queries=[
        VectorizableTextQuery(text=chunk.text,
                              k_nearest_neighbors=20,
                              fields="description_vector,usage_phrases_vector")
    ],
    query_type=QueryType.SEMANTIC,                # L2 reranker
    semantic_configuration_name="ontology-semantic-config",
    top=20,
    filter=f"frequency_in_kg gt 0",
)

# View 2: HyDE — small-LLM-generated hypothetical predicate descriptions
hyde_text = small_llm.generate(hyde_prompt(chunk.text))
results_hyde = search_client.search(
    search_text=hyde_text,
    vector_queries=[
        VectorizableTextQuery(text=hyde_text,
                              k_nearest_neighbors=20,
                              fields="description_vector")  # match against descriptions
    ],
    query_type=QueryType.SEMANTIC,
    semantic_configuration_name="ontology-semantic-config",
    top=20,
)

# View 3: entity-typed — filtered to predicates valid between detected types
detected_types = type_classifier(chunk)  # ["Person", "Organization"]
type_filter = " or ".join(
    f"(domain_classes/any(c: c eq '{a}') and range_classes/any(c: c eq '{b}'))"
    for a in detected_types for b in detected_types
)
results_typed = search_client.search(
    search_text=chunk.text,
    vector_queries=[
        VectorizableTextQuery(text=chunk.text, k_nearest_neighbors=30,
                              fields="description_vector")
    ],
    filter=type_filter,                           # the key constraint
    top=30,
)

# Union and rank by view-agreement
all_predicates = {}
for view_name, results in [("surface", results_surface),
                           ("hyde", results_hyde),
                           ("typed", results_typed)]:
    for hit in results:
        pid = hit["id"]
        if pid not in all_predicates:
            all_predicates[pid] = {"hit": hit, "views": set(), "score": 0.0}
        all_predicates[pid]["views"].add(view_name)
        all_predicates[pid]["score"] += hit["@search.rerankerScore"] or hit["@search.score"]

# Rank: predicates appearing in more views first, then by summed score
slice_predicates = sorted(
    all_predicates.values(),
    key=lambda x: (len(x["views"]), x["score"]),
    reverse=True,
)[:budget_predicates]                             # e.g., top 30
```

The relevant features each step uses:

- **`VectorizableTextQuery`** uses an integrated vectorizer (configured on the index) that calls Azure OpenAI embeddings for you. You don’t embed the query yourself — the search service does it, with the same embedding model the index was built with. This is one of the most underused features; it removes a class of “wrong embedding model” bugs.
- **`fields="description_vector,usage_phrases_vector"`** queries multiple vector fields in one request. Each contributes its own ranked list; RRF merges them. This is how you get robustness across the asymmetric-embedding-spaces problem.
- **`filter`** is OData syntax. The `domain_classes/any(...)` pattern is how you do “predicate’s domain includes one of X, Y, Z”. Filters can be applied as **prefilter** (reduces the search space before vector search runs) or **postfilter** (filter after k-NN). For type-constrained slicing, prefilter is what you want — it constrains the candidate space *before* embeddings get involved, so k=30 returns 30 type-compatible candidates rather than 30 unfiltered candidates of which maybe 8 happen to be type-compatible.
- **`semantic_configuration_name`** points at a config that names the title/keyword/content fields the L2 reranker should attend to. For the ontology index, that’s `canonical_name` (title), `aliases` (keywords), `description` (content). The reranker then re-scores the top 50 hybrid results using cross-attention.
- **`@search.rerankerScore`** is the L2 reranker score (0–4 range, higher is better); it’s reported separately from `@search.score` (the RRF-merged L1 score). For ranking across views, use `rerankerScore` when present and fall back to `score` otherwise.

**Why this beats a hand-rolled FAISS notebook:**

- One vectorizer config means the embedding model is the same at index-time and query-time, automatically. No “I changed the embedding model and forgot to re-embed the query” bugs.
- The L2 reranker is doing real work — empirically, ~25–40% of queries have their top-1 result *change* after L2 rerank. You’d have to host a cross-encoder yourself to replicate this.
- Filters compose with vector search in a way that FAISS doesn’t natively support. Hand-rolled equivalents (filter the corpus, then build a per-filter FAISS index, or post-filter and pad to k) are noticeably worse on recall.
- The integrated vectorizer fires once per query, server-side, with a managed-identity-authenticated call to your Azure OpenAI deployment. Auth, retry, and cost monitoring are handled.

#### Indexing the ontology (where the data comes from)

You’re not crawling a corpus — you’re loading a curated ontology. Two reasonable patterns:

**Pattern 1: Push from a Spark notebook.** From your Fabric Notebook (or Synapse Spark, in the interim), iterate over the OWL/Turtle source, build a JSON document per predicate, and use the Azure AI Search REST API or `azure-search-documents` SDK to push. This is the simplest pattern and the one you want for a curated ontology that’s refreshed weekly.

**Pattern 2: Indexer + skillset.** AI Search has a built-in “indexer” pattern that pulls from an Azure data source (Blob Storage, Cosmos DB, SQL DB) and runs a “skillset” (chained transformations including Text Split, embedding generation via an `AzureOpenAIEmbeddingSkill`, custom skills via Azure Functions). For an ontology this is overkill — your source is structured, not free text — but it’s worth knowing about because the document/chunk index (Role 2) often does use this pattern.

Refresh cadence: weekly for the ontology index is fine, matching the ODKE+ pattern from Part D.6. You don’t need real-time index updates for a curated schema. When you do update, do it as an upsert keyed by `id` (the predicate IRI) so old documents are replaced atomically.

### F.3 Role 2: The document / chunk index

This is the more familiar Azure AI Search use case. It serves two purposes in our pipeline:

1. **Few-shot example retrieval** for the dynamic KB-context prompts (Part A.2, A.3). Given a current chunk, retrieve the top-N most similar chunks that have already been extracted-and-validated, and use their `(sentence, triplets)` pairs as in-context examples.
1. **Entity disambiguation** against previously extracted entities. Given a candidate subject string from a fresh extraction, find existing entities in the KG with similar surface forms and types, to decide between “merge with existing” and “mint new node” (Wikontic-style entity normalization).

#### Index schema

```
document-chunks index
├─ chunk_id            : string (key)
├─ document_id         : string (filterable, the source doc URI)
├─ chunk_text          : string (searchable, retrievable)
├─ chunk_text_vector   : Collection(float) (vector, dim=1536, HNSW)
├─ entity_types_present : Collection(string) (filterable)
├─ extracted_triples   : Collection(complex) (retrievable; serialized post-validation)
├─ extraction_status   : string (filterable: "validated" | "pending" | "rejected")
├─ chunk_position      : Edm.Int64 (sortable)
├─ source_url          : string (retrievable)
├─ created_at          : DateTimeOffset (filterable, sortable)
└─ confidence_avg      : double (filterable, sortable)
```

Two filters do most of the work:

- `extraction_status eq 'validated'` — only retrieve few-shot examples from chunks whose triples have passed grounding + corroboration. Otherwise you’re feeding the LLM noisy examples.
- `entity_types_present/any(t: t eq '{type}')` — when the current chunk’s detected types are `[Person, Organization]`, prefer few-shot examples that contain those same types. This is the analog of Papaluca et al.’s “at most 2 per relation type” diversity rule, applied at retrieval time rather than at prompt-assembly time.

#### Query pattern for few-shot retrieval

```python
results = search_client.search(
    search_text=current_chunk.text,
    vector_queries=[
        VectorizableTextQuery(text=current_chunk.text, k_nearest_neighbors=20,
                              fields="chunk_text_vector")
    ],
    query_type=QueryType.SEMANTIC,
    semantic_configuration_name="chunks-semantic-config",
    filter=f"extraction_status eq 'validated' and document_id ne '{current_chunk.document_id}'",
    top=10,
)
# Then in post-processing:
# - cap at ~5 examples (Papaluca's optimum from Part A.3)
# - enforce diversity: at most 2 examples per dominant relation type
```

The `document_id ne '{current_chunk.document_id}'` filter prevents leakage — you don’t want few-shot examples drawn from the same document the LLM is currently extracting from, because in-document phrasing duplication would inflate apparent quality.

#### The bootstrapping problem (and how to solve it)

A fresh deployment has *no* validated chunks in the index. Cold-start few-shot retrieval has nothing to retrieve. Three pragmatic answers:

1. **Seed the index with a curated set of examples.** Hand-craft 50–200 high-quality `(chunk, triples)` pairs spanning your major entity types and relation patterns. Mark them `extraction_status='validated'` and a high `confidence_avg`. This is the seed. It pays for itself within a week.
1. **Promote chunks to the index after grounding + corroboration succeeds.** Every time a chunk’s extracted triples clear the Grounder (Part A.5) and Corroborator, write the chunk back to the AI Search index with `extraction_status='validated'`. The index grows organically as the pipeline runs.
1. **Use a separate bootstrapping prompt for the first N chunks** that omits few-shot examples and relies more heavily on ontology grounding. Quality will be lower at the start; that’s expected and recoverable as the index fills.

### F.4 The interaction with Foundry agents

In the target architecture (Part E.2), AI Search lives behind Foundry agents. The two integration patterns:

**Pattern A: Foundry agent calls AI Search via tool/function calling.** The agent’s tool definition exposes `search_ontology(chunk_text, view_type, filters)` and `search_chunks(chunk_text, type_filter)`. The agent decides when and how often to call. This gives the agent autonomy and works well for the multi-view ontology retrieval — the agent fires three calls in parallel and processes results. Cost: more LLM tokens spent on tool-call orchestration.

**Pattern B: Prompt Flow node calls AI Search before the agent.** The Prompt Flow DAG has an explicit “ontology slice” node that runs the multi-view query deterministically, formats the slice, and passes it to the extractor agent in a fixed prompt slot. Agent is dumber and cheaper; orchestration is explicit and debuggable.

For a production pipeline I’d choose **Pattern B** every time. Multi-view ontology retrieval is a deterministic preprocessing step; you don’t want LLM-token-cost variance on it, and you want to be able to reason about it independently of the extractor’s behavior. Pattern A is fine for exploratory work.

There is also a newer mode called **agentic retrieval** (2025-11-01-preview API) where AI Search itself decomposes the query, runs sub-queries in parallel, semantically reranks each, and merges. This is interesting for downstream RAG over the *triple store* but less interesting for ontology slicing, because ontology slicing benefits from view-shapes you control explicitly (HyDE, type-filtered, surface) rather than letting the service decompose for you.

A note on the deprecation: **Azure OpenAI “On Your Data”** (the old “BYO data” mode where Azure OpenAI directly integrated with AI Search) is being deprecated. Microsoft is pointing customers at **Foundry Agent Service** with **Foundry IQ** (the rebranded knowledge-source abstraction) instead. The patterns above use direct AI Search SDK calls, which continue to work in both the old and new architectures.

### F.5 Cost and capacity sizing

Two practical considerations:

**Tier and replicas.** Semantic ranker requires **Standard tier or above** (S1, S2, S3) — it is not available on Free or Basic. For a hybrid TrustGraph/ODKE+ pipeline you want at least S1, and likely S2 if you’re indexing a meaningful enterprise corpus. Replicas affect query throughput; partitions affect storage and indexing throughput. A typical starting point: S2 with 2 replicas + 1 partition for the ontology index, scaling out replicas if QPS climbs.

**Vector storage.** Each vector field at dim=1536 and float32 is 6 KB per document. For an ontology of 200 predicates with two vector fields, that’s 2.4 MB — negligible. For a chunk index of 1M chunks with one vector field, it’s 6 GB — meaningful but well within tier limits. AI Search supports **scalar quantization** (int8) and **binary quantization** to reduce vector storage 4–32×. Consider these once your chunk index gets large; they have minor recall cost but big storage savings.

**Embedding model.** Use `text-embedding-3-large` (dim=3072) or `text-embedding-3-small` (dim=1536) deployed to your Foundry/Azure OpenAI endpoint. Configure the AI Search index’s vectorizer to point at that deployment with managed-identity auth. *Do not* mix embedding models across the same index — if you switch models, reindex.

**Query cost.** AI Search itself is a flat-rate tier service; you pay for the service, not per query. Embedding calls (when using the integrated vectorizer) hit your Azure OpenAI quota and are metered there. Semantic ranker has a free monthly quota (1,000 queries) and usage-based pricing above that. For the multi-view pattern (3 hybrid queries per chunk × N chunks per document × M documents), semantic-ranker quota can become the bottleneck before AI Search itself does. Worth modeling early.

### F.6 What this looks like end-to-end for one chunk

To make the role of AI Search concrete, here’s the full path for a single chunk in the target architecture:

```
Chunk arrives at Foundry Prompt Flow

  ▼
Node 1: Type detection (small-model agent)
  output: detected_types = ["Person", "Organization"]

  ▼
Node 2: Ontology slice retrieval (Python tool node)
  - hybrid query #1 (surface)   ──┐
  - hybrid query #2 (HyDE)        │── all to AI Search ontology-predicates index
  - hybrid query #3 (type-filtered)─┘  with semantic ranker
  - union, rank by view-agreement, take top-30
  output: ontology_slice (compact Format-3 serialization, ~600 tokens)

  ▼
Node 3: Few-shot retrieval (Python tool node)
  - hybrid query against AI Search document-chunks index
  - filter: extraction_status='validated', different document
  - take top-10, post-process to 5 with diversity cap
  output: few_shot_examples (~1,500 tokens)

  ▼
Node 4: Anchor discovery (Foundry agent, GPT-4-class)
  input: chunk
  output: anchors with character spans

  ▼
Node 5: Open extraction (Foundry agent, GPT-4-class)
  input: chunk + anchors + ontology_slice + few_shot_examples
  output: candidate triples (with anchor-grounded provenance)

  ▼
Node 6: Per-triple refinement (Foundry agent, smaller model)
  - per triple: targeted AI Search query against ontology with
    type filter from candidate types + relation phrase
  - LLM picks best canonical predicate or REJECT
  output: canonicalized triples

  ▼
Node 7: Grounder verification (Foundry agent, small fast model)
  output: verdicts (drop False)

  ▼
Node 8: Persist
  - triples → RDF triple store (Jena Fuseki on AKS) via SPARQL Update
  - PROV-O lineage → urn:graph:source named graph
  - chunk back to AI Search document-chunks index with
    extraction_status='validated' (closing the bootstrap loop)
```

AI Search shows up at Nodes 2, 3, and 6 — three distinct retrieval purposes, two distinct indices, one product. That’s the architecture.

### F.7 Sources for this section

- Microsoft Learn, *Hybrid Search Overview* (azure-ai-docs/articles/search/hybrid-search-overview.md). Hybrid query mechanics, RRF merging, semantic ranker layering.
- Microsoft Learn, *Semantic Ranking Overview* (azure-ai-docs/articles/search/semantic-search-overview.md). L2 reranker behavior, top-50 input, summarization step, semantic configuration.
- Microsoft Learn, *Hybrid Search Scoring (RRF)*. Score interpretation, debug subscores, vector weighting.
- Microsoft Learn, *Create a Hybrid Query*. `prefilter`/`postfilter`/`strictPostFilter`, `VectorizableTextQuery`, `filterOverride`.
- Microsoft Learn, *Relevance — Azure AI Search*. Agentic retrieval (2025-11-01-preview), L1/L2 scoring workflow.
- Microsoft Foundry Blog, *What’s new in Azure AI Foundry, September 2025*. Foundry IQ, Knowledge Sources abstraction, deprecation of Azure OpenAI “On Your Data”.
- DEV Community, *Azure AI Search Advanced RAG with Terraform*, Feb 2026. Production-pattern walkthrough, Knowledge Base object, sub-query decomposition.

-----

## Part G. Architecture for Your Specific Situation: Pilot Scale, Neo4j Endgame

Your constraints: pilot/exploratory, just you, flexible on Synapse, thousands of documents, batch nightly/weekly, Neo4j as the ultimate graph store with RDF as an intermediate. **This dramatically simplifies the architecture from Part E.** Most of what Part E recommended was sized for an enterprise production deployment with the goal of running RDF/SPARQL forever. Neither concern applies to you.

The most important design implication of “Neo4j is the endgame, RDF is intermediate”:

> **You don’t need to run an RDF triple store as infrastructure.** RDF can live transiently — in serialized Turtle files in blob storage during pipeline transit — and be loaded directly into Neo4j via the **neosemantics (n10s)** plugin, which ingests RDF/Turtle/RDFS/OWL natively into Neo4j with lossless round-trip. The PROV-O semantics that TrustGraph requires are preserved on the way in and queryable in Cypher on the way out.

This collapses a whole infrastructure tier. You don’t need Apache Jena, Stardog, GraphDB, or anything of that shape. You need Neo4j Aura (or Neo4j on a single VM for the pilot) and the n10s plugin. Done.

### G.1 Direct answer on Synapse for your situation

**Short answer: no, Synapse is not your best notebook home for this. Move to one of two alternatives, depending on which trade-off you prefer.**

The honest case against Synapse for *your* specific situation (thousands of docs, batch, just you, pilot):

- You don’t need Spark. Thousands of documents extracting nightly is squarely a single-VM workload. A Spark cluster’s marginal benefit is zero at this scale, and you pay for the cold-start latency every iteration.
- The cold-start latency (2–5 minutes per session resume on Synapse Spark pools) is the dominant friction in iterative prompt development. You’ll be doing 30–100 prompt iterations per session in a pilot, and that overhead is brutal.
- You’re paying for cluster compute that idles between LLM calls, which is most of the pipeline’s wall-clock time when extraction is LLM-bound.
- Synapse’s prompt versioning, eval, and observability story is weaker than the alternatives — and at pilot stage, those tools are *more* important, not less, because you’re iterating on prompts constantly.
- You don’t need the Synapse Pipelines orchestration layer for a nightly batch job; Foundry Prompt Flow or even a single Python script invoked by an Azure Function timer trigger covers this fine.

**Two viable replacements, in priority order:**

**Option 1 (recommended for your case): Microsoft Foundry + Foundry Notebooks for development, Foundry Prompt Flow for the production-shape pipeline.**

This is what I’d actually pick if I were starting your project today. Microsoft Foundry (the rebrand of Azure AI Foundry, late 2025) is purpose-built for LLM workflows. It gives you:

- Notebook environment hosted in the Foundry portal — interactive iteration without Spark cold-start.
- Prompt Flow for the orchestration DAG — visual, debuggable, version-controlled, deployable as an endpoint or run as a batch job.
- Built-in evaluation service (groundedness, faithfulness, custom graders) for measuring extraction quality without hand-rolling eval infrastructure.
- Application Insights integration for end-to-end tracing of every LLM call, retrieval, and tool invocation.
- Structured-output enforcement and JSON schema validation as a primitive, not a hand-rolled retry loop.
- Direct integration with Azure AI Search and Azure OpenAI under managed identity.
- One project, one billing surface, one auth surface.

**Option 2 (if you want maximum flexibility and Python ergonomics): Azure Machine Learning notebooks (or even just a VS Code remote-attached compute instance).**

If you find Foundry’s opinions too constraining, AML compute instances give you a vanilla JupyterLab/VS Code environment on a VM with managed identity, ADLS Gen2 mount, and all the Azure SDKs preinstalled. Faster startup than Synapse Spark, no cluster, easy to attach VS Code remotely. The downside is that you don’t get Foundry’s prompt-flow, evaluation, and observability primitives — you’re back to building those yourself. For a pilot where you’re still figuring out what the pipeline looks like, that flexibility is sometimes welcome.

**A third option I’d avoid: Fabric Notebooks.** They’re nominally the successor to Synapse Spark, and the cold-start is improved, but they still center on Spark and are tuned for data-engineering workloads rather than LLM loops. For your scale you don’t need Spark, and Fabric’s LLM-loop primitives are weaker than Foundry’s. The migration assistant is an option if you must stay on Spark for some reason — but for a pilot moving toward production, leapfrog directly to Foundry.

**The recommendation:** for a pilot at this scale, **use Foundry Notebooks for the iterative work, then graduate the stable pieces to Foundry Prompt Flow** for the nightly batch run. You can do everything you need in Foundry Notebooks today and the migration to Prompt Flow is mechanical when you’re ready.

### G.2 The recommended pilot architecture

Sized for thousands of documents, batch, single user, Neo4j endgame:

```
┌─────────────────────────────────────────────────────────────────────────┐
│  STORAGE                                                                 │
│  ───────                                                                │
│  - Azure Data Lake Storage Gen2 (single account, hierarchical namespace) │
│      raw/      = source documents (PDFs, HTML, text)                     │
│      chunks/   = chunked text + metadata (Parquet)                       │
│      ontology/ = OWL/Turtle ontology snapshots, weekly versioned         │
│      slices/   = pre-computed per-entity-type ontology snippets (JSON)   │
│      triples/  = extracted triples in Turtle format with PROV-O          │
│      audit/    = sampled triples for human review (JSON/CSV)             │
│  - This is your single source of truth. Everything else is derived.      │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  COMPUTE / ORCHESTRATION                                                 │
│  ─────────────────────────                                              │
│  - Microsoft Foundry project                                             │
│      Notebooks      → ontology building (iterative)                      │
│                     → ontology slicing (iterative, hybrid TG/ODKE+)      │
│                     → ad-hoc evaluation runs                             │
│      Prompt Flow    → the nightly extraction pipeline (DAG)              │
│      Agents         → individual LLM-bound steps (extractor, grounder,   │
│                       refiner, anchor discovery, type classifier)        │
│      Evaluation     → groundedness, faithfulness, custom graders         │
│      Model deploys  → GPT-5 / GPT-4.x for capability-bound steps         │
│                     → GPT-4.1-mini / Phi for grounder, HyDE, type class. │
│                     → text-embedding-3-large for embeddings              │
│  - Application Insights for observability                                │
│  - Azure Functions (Timer trigger) to kick off the nightly Prompt Flow   │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  RETRIEVAL                                                               │
│  ─────────                                                              │
│  - Azure AI Search (S1 tier with semantic ranker enabled)                │
│      Index 1: ontology-predicates                                        │
│        (predicate definitions + descriptions + 2 vector fields,          │
│         see Part F.2)                                                    │
│      Index 2: ontology-classes                                           │
│        (OWL class definitions, parents/children, instance counts)        │
│      Index 3: document-chunks                                            │
│        (chunk text + 1 vector field + extracted_triples + status filter) │
│  - Integrated vectorizer points at Foundry's text-embedding-3-large      │
│    deployment via managed identity                                       │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  GRAPH                                                                   │
│  ──────                                                                 │
│  - Neo4j Aura Professional (Azure Marketplace)                           │
│    PILOT: smallest tier, ~$65/mo equivalent, fully managed               │
│  - Plugins: APOC + neosemantics (n10s)                                   │
│  - Three node namespaces:                                                │
│      :Resource          = entities (typed)                               │
│      :Statement         = reified triples for confidence/provenance      │
│      :PROV_Activity, :PROV_Entity = lineage                              │
│  - Triples written via n10s.rdf.import.inline using the Turtle blobs     │
│    from triples/ in ADLS                                                 │
│  - Cypher for analytical queries; n10s.rdf.export.* for round-trip       │
│    if you ever need RDF semantics for downstream tools                   │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  OBSERVABILITY & GOVERNANCE (cuts across)                                │
│  ────────────────────────────────────────                               │
│  - Application Insights (Foundry-native traces)                          │
│  - Azure Key Vault (model keys, Neo4j Aura creds)                        │
│  - Microsoft Entra ID (managed identity for service-to-service auth)     │
│  - Azure DevOps or GitHub (notebook + Prompt Flow versioning)            │
│  - Power BI (optional) for the audit-sample dashboard                    │
└─────────────────────────────────────────────────────────────────────────┘
```

That’s the whole architecture. Five Azure services (ADLS, Foundry, AI Search, Neo4j Aura, Functions for scheduling) plus the cross-cutting concerns (Key Vault, Entra ID, Application Insights, source control). No Spark cluster, no Kubernetes, no triple store you have to operate.

**Approximate monthly cost at pilot scale** (rough order-of-magnitude — pricing changes frequently and depends on region):

- ADLS Gen2: under $20 for thousands of documents and derived artifacts.
- Microsoft Foundry: pay-per-use for LLM and embedding calls. For thousands of docs nightly, expect tens to a few hundred dollars depending on model mix; the GPT-4-class extractor dominates.
- Azure AI Search S1: roughly $250/mo for the service; semantic ranker has a free 1k/mo quota and modest usage pricing above.
- Neo4j Aura Professional: starts around $65/mo for the smallest professional instance.
- Azure Functions Consumption tier: effectively free at this volume.
- Total: low thousands per month, dominated by the LLM calls.

A self-hosted alternative (Neo4j Community on a B2s VM, AML compute instance, no managed AI Search) shaves maybe $300/mo at the cost of operational overhead you don’t want during a pilot.

### G.3 The five-notebook structure for your Foundry workspace

You currently have ontology-building and ontology-slicing notebooks (the latter with the integrated TrustGraph/ODKE+ logic). Decompose into five notebooks; each is independently runnable and writes its outputs to ADLS:

**Notebook 1: `01_ontology_building.ipynb`**

What it does: from a sample of documents, run the predicate-discovery workflow (Part B.3) to produce an OWL/Turtle ontology. Uses the competency-question pipeline from Feng et al. (Part B.2.2), aligns to Wikidata where possible, mints new predicates where not. Writes to `ontology/v{N}.ttl`.

This is the notebook that already exists in your Synapse workspace. Port it to Foundry largely as-is. The main change: replace any in-process FAISS calls with calls to the Azure AI Search ontology-classes index, and replace any direct Wikidata SPARQL calls with cached lookups against a Wikidata-properties subset stored in ADLS (the pre-filtered ~3,000 properties from Feng et al.’s recipe).

**Notebook 2: `02_ontology_slicing.ipynb`**

What it does: from the latest ontology, generate per-entity-type slices in the compact Format-3 serialization (Part D.5). Writes to `slices/{entity_type}.json`. This is the offline pre-cache from Part D.6 / ODKE+ Phase 0.

This is one half of your current second notebook — pull it out as its own job. Cadence: weekly, after any ontology refresh. Single Python pass, no Spark needed.

**Notebook 3: `03_extraction_dev.ipynb`**

What it does: the iterative LLM-loop development notebook. End-to-end on one document or one chunk at a time, with all the inspection and tweaking knobs you want. Implements the six-phase composite from Part D.8 (anchor → ontology slice retrieval → open extraction → refinement → grounding → store), but interactively, with rich display of intermediate state.

This is the *other* half of your current second notebook — the integrated TrustGraph/ODKE+ extraction logic. Port it to Foundry. Use Foundry’s Azure OpenAI deployment for the model calls under managed identity. Use Azure AI Search SDK for the ontology slice retrieval (replacing whatever in-process retrieval you have today).

The fact that this is in a notebook is correct for the pilot. As patterns stabilize, individual cells get lifted out into Prompt Flow nodes (Notebook 5 below).

**Notebook 4: `04_evaluation.ipynb`**

What it does: runs Ontology Conformance, Faithfulness (Wesslund et al.’s metrics from Part B.2 P6), and a small held-out F1 evaluation against a hand-curated 50–100-triple gold set. Writes to `audit/` with weekly versioning.

You don’t have this yet, almost certainly. Build it early — the rest of the project gets much faster when you have a one-button regression check.

**Notebook 5 (eventually): `05_prompt_flow_definition.flow.dag.yaml`**

What it does: the Foundry Prompt Flow DAG that runs the production-shape extraction nightly. Its nodes are direct lifts from Notebook 3, but as parameterized, deployable steps with Application Insights tracing, retry policies, and structured outputs.

You don’t build this on day one. You build it after Notebook 3 has stabilized and you trust the pipeline. Then you wire up the timer-triggered Azure Function and you have a production batch pipeline.

### G.4 The end-to-end nightly run, as a sequence

Once Notebook 5 is in place, the nightly batch runs like this:

```
00:00  Azure Function timer trigger fires
       → invokes Prompt Flow run via Foundry REST API
       → passes target ADLS path: raw/{date}/

00:01  Prompt Flow node: list-new-documents
       → enumerates raw/{date}/, filters out already-extracted (state in ADLS)

00:02  Prompt Flow fanout: process_document (parallel, batch_size=20)
       For each document:
         a. Chunk → Parquet at chunks/{doc_id}.parquet
         b. For each chunk:
            i.   Type detection (small model)
            ii.  Ontology slice assembly:
                 - Look up cached slices[type] from slices/
                 - HyDE call (small model)
                 - Multi-view AI Search hybrid retrieval (3 calls)
                 - Hierarchical expansion via ontology graph
                 - Compress to Format 3
            iii. Few-shot retrieval from AI Search document-chunks index
            iv.  Anchor discovery (capable model, structured output)
            v.   Open extraction (capable model, structured output)
            vi.  Per-triple refinement (small model)
            vii. Grounder verification (small model, binary)
            viii.Persist accepted triples → triples/{doc_id}.ttl with PROV-O
            ix.  Promote chunk → AI Search document-chunks index with
                 extraction_status='validated'

00:30  Prompt Flow node: load-to-neo4j
       → For each new triples/*.ttl in this run:
           cypher_shell << "CALL n10s.rdf.import.fetch(
             '<adls_sas_url>/triples/{doc_id}.ttl', 'Turtle'
           )"
       → Or use n10s.rdf.import.inline if files are small

00:35  Prompt Flow node: run-evals
       → Notebook 4 logic: OC, Faithfulness, gold-set F1
       → Write metrics to Application Insights custom events
       → If precision < 95% threshold, raise alert (Action Group → email)

00:40  Prompt Flow node: sample-for-audit
       → Random sample 100 newly-ingested triples
       → Write to audit/{date}.csv for the next morning's human review
```

This is one run. A single Foundry Prompt Flow definition, scheduled by Azure Functions. The same Prompt Flow can be invoked manually with a smaller document list for ad-hoc runs from your dev notebook.

### G.5 Why neosemantics is the right ingestion pattern for you

A few details worth knowing because they shape how you write the extraction outputs:

**n10s ingests Turtle/RDF/JSON-LD directly into Neo4j, lossless and round-trippable.** You write Turtle in your extraction step (it’s easy to template, easy to validate, and it’s TrustGraph-compatible), and n10s loads it via `CALL n10s.rdf.import.fetch(url, 'Turtle')` or `CALL n10s.rdf.import.inline(payload, 'Turtle')`. Imported RDF can be exported back to RDF without losing a single triple. This is what makes RDF-as-intermediate work cleanly.

**OWL ontologies are a first-class ingestion target.** `CALL n10s.onto.import.fetch(ontology_url, 'Turtle')` loads your OWL ontology into Neo4j as a typed graph that n10s can use to validate triples against (via SHACL) and to do simple inferencing on. So the same OWL file your extractor uses as a slice source can be loaded into Neo4j as a metadata layer.

**The graph config (`n10s.graphconfig.init`) is global and one-time.** Set it during initial Aura instance setup. Three settings to know about:

- `handleVocabUris`: `'SHORTEN'` (default) maps URIs to label-style names using namespace prefixes; `'KEEP'` preserves full URIs as labels (useful if your downstream tooling expects IRI semantics).
- `handleMultival`: how to handle properties with multiple values. For triple stores, `'ARRAY'` is generally what you want.
- `handleRDFTypes`: `'LABELS'` turns `rdf:type` triples into Neo4j node labels (which is the natural mapping); `'NODES'` keeps them as separate nodes (more faithful to RDF but worse Cypher ergonomics).

For your pilot: `SHORTEN`, `ARRAY`, `LABELS`. You can change later.

**Reified statements for confidence and provenance.** Plain triples lose the metadata you care about. You have two reasonable choices in Neo4j:

- **n10s reification mode:** n10s supports an `RDFStar` mode where edge properties are first-class, mapping cleanly from RDF-star. This is the cleanest match for TrustGraph-style metadata.
- **Manual statement nodes:** instead of edges directly, write `(:Person)-[:HAS_STATEMENT]->(:Statement)-[:HAS_OBJECT]->(:Person)` with confidence/source on the `:Statement` node. More verbose but more queryable.

For PROV-O lineage, write the lineage triples in the same Turtle file as the facts (TrustGraph already does this naturally with named graphs). n10s will preserve the lineage as a queryable subgraph.

**One important caveat.** n10s preserves RDF semantics including named graphs, but Neo4j itself doesn’t have first-class named graphs the way an RDF triple store does. n10s emulates them through node labels and properties on `:Statement` nodes. For your case (RDF-as-intermediate, Neo4j-as-endgame) this is fine — you don’t need SPARQL named-graph semantics for downstream queries; you need Cypher queries that can traverse facts and lineage. Both are present, just under a different model.

### G.6 The migration path from your current Synapse setup

You have two notebooks today — ontology building and integrated TrustGraph/ODKE+ slicing-and-extraction. Here’s a low-risk migration sequence I’d actually follow:

**Week 1: Stand up the new infrastructure alongside Synapse.**

- Provision: ADLS Gen2 (one storage account), Foundry project, Azure AI Search S1, Neo4j Aura Professional smallest instance, Key Vault.
- Deploy: GPT-4-class model + GPT-4.1-mini + text-embedding-3-large in Foundry.
- Install n10s on the Aura instance, run `n10s.graphconfig.init`.
- Verify: end-to-end, you can call Foundry from a local Python script, hit AI Search, write to Neo4j.

**Week 2: Port the ontology-building notebook (Notebook 1).**

- Move it as-is into Foundry Notebooks. Keep the same Python code, just change the storage targets and model endpoints. Run on the same source documents you’ve been using; verify outputs match.
- Index the ontology into AI Search ontology-predicates and ontology-classes indices using a one-shot push from the notebook.

**Week 3: Port the extraction notebook into the dev shape (Notebook 3).**

- Pull the slicing logic out into Notebook 2 (per-entity-type pre-cache). Run weekly.
- Refactor your integrated TrustGraph/ODKE+ extraction into Notebook 3 with the six-phase composite from Part D.8. Use AI Search for the slice retrieval, replacing whatever in-process retrieval was in your Synapse notebook. Use Foundry agents for the LLM calls.
- Output Turtle to ADLS. Load to Neo4j Aura via n10s. Verify a small batch end-to-end.

**Week 4: Build the eval notebook (Notebook 4) and a small gold set.**

- Hand-curate 50 high-quality test triples from a representative document subset. This is your regression baseline.
- Implement OC and Faithfulness from Wesslund et al. (Part B.2 P6). Add a simple F1 against the gold set.
- This is the moment when iteration speed jumps — every prompt change can be evaluated against a fixed baseline in minutes.

**Week 5+: Scale up to full corpus, then graduate to Prompt Flow.**

- Run Notebook 3 against the full thousands-of-docs corpus, batched. Profile cost and latency.
- Once stable, lift the cells into a Foundry Prompt Flow definition (Notebook 5). Schedule via Azure Functions timer. Decommission the Synapse workspace.

The Synapse notebooks keep running in parallel for as long as you want. Don’t decommission until Foundry is producing equivalent or better outputs on the same input set, by your own eval metric.

### G.7 What you can defer until you grow out of pilot

These all become important at production scale, but you don’t need them yet:

- **Spark.** Skip until your corpus crosses ~100k documents or you start streaming.
- **A real RDF triple store.** Skip indefinitely if Neo4j + n10s covers your needs (likely the case).
- **Microsoft Purview.** Lineage is implicitly tracked through PROV-O in Neo4j and Application Insights; Purview is for organization-wide governance, not pilot extraction work.
- **CI/CD pipelines for prompts.** Treat prompts as notebook cells under git for now. Foundry Prompt Flow has built-in versioning when you graduate.
- **Multiple environments (dev/staging/prod).** One Foundry project is fine for a single user. Split when you have a teammate.
- **Custom-domain entity disambiguation models.** Use the AI Search hybrid retrieval against the chunks index for now (Part F.3); train a custom model only if downstream errors trace back to disambiguation specifically.
- **Synapse Spark itself.** As of mid-2026, Microsoft has migration assistants; the path off is well-trodden. Don’t fight to keep it.

### G.8 The bottom line

For a pilot at thousands of documents heading toward Neo4j as the production graph store, the architecture is unambiguous: **ADLS for storage, Foundry for compute and orchestration, AI Search for retrieval, Neo4j Aura with n10s for graph, RDF/Turtle as the wire format between extraction and ingest.** Five notebooks decompose your current two, with an eval notebook added that you don’t have yet. Synapse exits the picture; nothing else in your existing flow is wasted, because the LLM logic, prompts, and ontology-building approach all port cleanly.

The single most important thing this architecture buys you is **iteration speed.** Foundry Notebooks start in seconds. AI Search vectorization is server-side and consistent. Neo4j Aura needs no operating. n10s collapses the RDF-vs-LPG fork. Application Insights gives you an inspectable trace of every LLM call. At pilot stage, all of those compound: an architecture that is 10× simpler operationally is one where you can run 10× as many prompt iterations per day, and prompt iteration count is the rate-limiting reagent for triplet-extraction quality at this stage.

### G.9 Sources for this section

- Microsoft Learn, *What is Microsoft Foundry?* and *Prompt flow in Microsoft Foundry portal*. Foundry as the LLM-loop platform.
- Neo4j Labs, *neosemantics (n10s) User Guide*. RDF/OWL ingestion, lossless round-trip, graph config, SHACL validation, model mapping. https://neo4j.com/labs/neosemantics/
- Azure Marketplace, *Neo4j Aura* listings (pay-as-you-go and Annual). Managed Neo4j on Azure with bill consolidation.
- Neo4j blog, *Neo4j AuraDB Enterprise Now Available on Microsoft Azure*, 2025. GA announcement and Azure-specific operational notes.
- neo4j-partners/hands-on-lab-neo4j-and-azure (GitHub). Working example combining Microsoft Foundry, Microsoft Agent Framework, and Neo4j Aura for KG construction from SEC 10-K filings — directly analogous to your workload.

-----

## Part H. Building the 50–200 Triple Gold Standard

This is the deliverable that makes everything else measurable. Without it, every prompt change is a guess, every model swap is a coin flip, and every claim about pipeline quality is unfalsifiable. With it, you can A/B-test prompts in minutes and have a defensible answer when someone asks “did this change make extraction better.”

The temptation is to skip the rigor — “I’ll just write 50 triples that look right” — and the resulting dataset is unusably noisy. The empirical literature is clear: even expert annotators agree on triples about as often as they disagree. The NLPCONTRIBUTIONGRAPH study reported intra-annotator F1 of **22.31%** at the triple level (the *same* annotator, re-annotating their own work months later). The SemRep predication study’s main-phase IAA started at 0.415 and only reached 0.536 after iterative guideline tightening. Triple annotation is hard, and naive approaches produce a “gold” set that’s actually pyrite. This part is about doing it properly.

### H.1 What you’re actually building, and why size matters

A gold standard for triplet extraction is not just a list of triples. It’s a structured artifact with three layers:

1. **The annotated documents themselves** — the source text, with character spans marking entities, relations, and attribute values.
1. **The triples** — `(subject, predicate, object)` plus qualifiers (time, source, confidence), each linked back to the supporting span(s).
1. **The annotation guidelines** — the operational definition of what counts as a valid triple, how to handle edge cases, and what’s intentionally out of scope.

The third layer is the one everyone underestimates. **The guidelines are the gold standard.** The annotated triples are an instantiation of the guidelines on a sample of documents. If the guidelines are vague, the triples will be inconsistent, and the eval set will misclassify your pipeline’s behavior.

**On the size question (50 vs. 200):**

For a pilot, 50–100 triples is sufficient if the documents are representative and the guidelines are tight. The PICKLE biomedical corpus is 250 abstracts; SemRep’s predication gold standard is 500 sentences with 1,371 predications. Your bar is much lower because you’re using this as a regression-detection baseline, not as a public benchmark.

The number that actually matters: **the gold set should be diverse enough that a 5-percentage-point change in F1 is statistically meaningful.** With 50 triples, a single misclassified triple shifts precision by 2 points; you’ll struggle to distinguish real improvements from noise. With 100–150 triples you get the signal-to-noise ratio that makes daily iteration productive. Above 200 you’re spending time on diminishing returns relative to other parts of the pipeline.

**My practical recommendation:** target **120–150 high-quality triples** distributed across **40–60 source chunks** drawn from **15–25 documents**. This sits in the productive zone and is achievable in ~3 days of focused work for a single annotator using the protocol below.

### H.2 The five-phase protocol

Don’t try to do this in one sitting. The protocol below is sequential by design, and skipping phases is the single most common cause of unreliable gold sets.

```
Phase 1: Scope definition          (~half day)
   ↓
Phase 2: Document & chunk sampling (~half day)
   ↓
Phase 3: Pilot annotation round    (~1 day)
   ↓ ← guideline refinement loop
Phase 4: Full annotation           (~1.5 days)
   ↓
Phase 5: Adjudication & freeze     (~half day)
```

**Phase 1 — Scope definition.** Before you annotate anything, write the answers to these questions in a single document. This document becomes your annotation guidelines.

- Which entity types are in scope? List them. For each, write a one-line definition and 2–3 examples from your actual corpus. Out-of-scope types (e.g., “we don’t annotate generic locations” or “we don’t extract software versions”) get listed explicitly.
- Which predicates are in scope? Pull the top 30–50 from your current ontology. For each, write its formal description and 2–3 surface phrasings that map to it. Be ruthless: if a predicate is rarely used or hard to define, exclude it from the gold set.
- What’s the unit of annotation? “Sentence-level triples only” vs. “cross-sentence triples allowed if both entities co-refer within the same paragraph.” Pick one. The simpler choice is sentence-level for the pilot.
- What about implicit triples? “John Smith, the CEO” supports `(John_Smith, role, CEO)` only if you decide it does. Document the call.
- What about hedged/uncertain statements? “Acme may acquire Initech” — annotate or skip? Pick a rule.
- What about negations? “Acme is *not* headquartered in Boston” — explicit annotation, skip, or annotate with a `negated` qualifier? Pick a rule.

If you’re working alone (the pilot case), this document still matters — it’s what stops you from drifting between Tuesday’s annotation decisions and Friday’s.

**Phase 2 — Document and chunk sampling.** Don’t randomly sample. Stratify deliberately:

- Choose **15–25 documents** spanning the diversity of your corpus (date range, source types, author/department if applicable, length).
- From each document, choose **2–4 chunks** (typically 2–5 sentences each, ~150–400 tokens) using stratified sampling:
  - 60% chunks rich in your top-10 predicates (high recall signal)
  - 25% chunks with edge cases — implicit references, lists, hedging, negation (these are where models fail)
  - 15% chunks that contain *none* of your target predicates (negative space — the pipeline shouldn’t hallucinate triples here)

The negative-space chunks are non-negotiable. Without them, your eval set only measures recall and never precision against the empty case. A pipeline that always extracts something will look fine on a corpus full of true positives.

This gives you 30–100 chunks. Aim for 40–60 chunks producing 120–150 triples — roughly 2–4 triples per chunk on average, with the negative-space chunks contributing zero.

**Phase 3 — Pilot annotation round.** This is the single most important phase, and it’s the one most often skipped.

- Annotate **5 chunks** end-to-end against your draft guidelines.
- Review your own annotations 24–48 hours later. Re-annotate the same chunks fresh, without looking at your prior work.
- Compare. The disagreements between your two passes are *bugs in the guidelines*, not bugs in your annotation. Update the guidelines for each disagreement: add a rule, add an example, add an explicit out-of-scope note.
- Repeat until two consecutive 5-chunk passes agree at >90% on triples (using F1 against your prior pass).

If you have a teammate available even for one afternoon, get them to annotate the same 5 chunks. Compare your annotations to theirs. The disagreements expose ambiguities you’ve stopped noticing because the rules feel obvious to you.

This is the iterative-guideline-refinement loop that PICKLE called out as the central methodology. Their target IAA was 0.6; for a single-annotator pilot, your target is intra-annotator F1 ≥0.85 across two separate passes. If you can’t reach that on yourself, no LLM will reach it either.

**Phase 4 — Full annotation.** With stable guidelines, annotate the remaining 35–55 chunks. Three rules:

1. Annotate in 2-hour blocks with breaks. Triple annotation produces accuracy decay around the 90-minute mark.
1. Maintain a “questions” log. Every time a chunk makes you stop and think for more than 30 seconds, log the chunk ID, the question, and your decision. These become guideline updates after the run.
1. Do not look at LLM outputs during annotation. (See H.4 on automation bias.)

After every 10–15 chunks, take a half-hour to re-read your guidelines and apply any updates from your questions log to the chunks you’ve already annotated. This keeps the dataset internally consistent.

**Phase 5 — Adjudication and freeze.** Final pass over the entire set:

- Consistency check: for every predicate, list all triples using it. Look for cases where the same surface form should have produced the predicate but didn’t, or vice versa. These are silent errors that don’t show up as guideline violations.
- Span check: every triple element must point at a character span in the source. If you can’t find the span, the triple is either wrong or implicit-and-shouldn’t-have-been-annotated.
- Type check: subject and object types match the predicate’s domain/range constraints from your ontology.
- Once it passes all three checks, **freeze it.** Tag the version (`gold_v1.0`), commit it to source control, and never edit a frozen gold set without bumping the version. When you regenerate eval metrics later, you’ll thank yourself for this.

### H.3 The data structure

The gold set is a directory in your `audit/gold/` ADLS path with this structure:

```
audit/gold/v1.0/
├── guidelines.md                  # The annotation guidelines, frozen
├── manifest.json                  # Document & chunk inventory
├── documents/
│   ├── doc_001.txt                # Source document
│   ├── doc_002.txt
│   └── ...
├── chunks/
│   ├── chunk_001.json             # One file per annotated chunk
│   ├── chunk_002.json
│   └── ...
├── gold_triples.ttl               # All triples in Turtle for n10s ingestion
└── gold_triples.json              # All triples in JSON for the eval harness
```

The chunk JSON format — this is the structure the eval harness reads:

```json
{
  "chunk_id": "chunk_001",
  "document_id": "doc_001",
  "chunk_text": "Acme Corp acquired Initech in 2019 for $2 billion. The deal was led by Acme's CFO Sarah Chen.",
  "char_offset_in_doc": 1240,
  "annotated_at": "2026-05-04",
  "annotator": "primary",
  "stratum": "predicate-rich",
  "anchors": [
    {"id": "a1", "text": "Acme Corp",   "type": "Organization", "char_start": 0,  "char_end": 9},
    {"id": "a2", "text": "Initech",     "type": "Organization", "char_start": 19, "char_end": 26},
    {"id": "a3", "text": "2019",        "type": "Date",         "char_start": 30, "char_end": 34},
    {"id": "a4", "text": "$2 billion",  "type": "MonetaryAmount","char_start": 39, "char_end": 49},
    {"id": "a5", "text": "Sarah Chen",  "type": "Person",       "char_start": 88, "char_end": 98},
    {"id": "a6", "text": "CFO",         "type": "Role",         "char_start": 84, "char_end": 87}
  ],
  "triples": [
    {
      "id": "t1",
      "subject":   {"value": "Acme Corp", "anchor_id": "a1", "iri": "myorg:AcmeCorp"},
      "predicate": {"value": "acquirer", "iri": "wdt:P127_inverse_acquirer"},
      "object":    {"value": "Initech", "anchor_id": "a2", "iri": "myorg:Initech"},
      "qualifiers": {
        "point_in_time": "2019",
        "monetary_amount": "$2 billion"
      },
      "confidence": "high",
      "notes": "Direct surface form match"
    },
    {
      "id": "t2",
      "subject":   {"value": "Sarah Chen", "anchor_id": "a5", "iri": "myorg:SarahChen"},
      "predicate": {"value": "position_held", "iri": "wdt:P39"},
      "object":    {"value": "CFO of Acme Corp", "anchor_id": "a6", "iri": "myorg:CFO_AcmeCorp"},
      "qualifiers": {
        "employer": "Acme Corp"
      },
      "confidence": "high",
      "notes": "Possessive 'Acme's CFO' resolves CFO to Acme."
    }
  ],
  "negative_space": [
    "No (Acme, headquartered_in, X) triple — location not stated.",
    "No (Sarah Chen, gender, X) — not stated, do not infer."
  ],
  "questions_log": []
}
```

A few details worth noting:

- **`anchors` are first-class.** Every triple element points at an anchor by ID, and every anchor has its character span. This is what makes AEVS-style restoration verification possible against your gold set.
- **`iri` fields capture canonical form.** This is what your pipeline’s refinement step is supposed to produce. If your pipeline outputs `wdt:P127` and your gold says `wdt:P127_inverse_acquirer`, the eval harness should know to count this as a predicate mismatch, not a hallucination.
- **`negative_space` is a list of explicit non-triples.** This is what catches a hallucinating pipeline. If your pipeline outputs `(Acme, headquartered_in, Boston)` from this chunk, the eval should fire a hard precision penalty because the gold set explicitly says that triple should not exist.
- **`confidence` is your annotation confidence**, not the pipeline’s. Mark a triple `low` if you genuinely had to think hard. The eval can compute separate metrics for `high`-confidence triples (the strict baseline) and the full set (the lenient baseline).
- **`notes` and `questions_log` are gold dust.** They’re how you remember why you made a call. When you revisit the gold set in 3 months, these are what stop you from re-litigating the same edge cases.

### H.4 LLM-assisted pre-annotation: when and how

The literature is split, and the split is informative.

**The case for LLM-assisted annotation:** the human-LLM collaborative protocols described by Hannah et al. (MEGAnno+) and confirmed in the 2024 LLM annotation survey reduce labeling cost 60–80% while maintaining quality, *when the human retains independent judgment*. The human-LLM oncology screening study saw an 80% reduction in articles needing manual annotation.

**The case against:** the Schroeder et al. 2025 pre-registered experiment (“Just Put a Human in the Loop?”) with 410 annotators and 7,000 annotations is the most important counter-evidence. **Showing crowdworkers LLM-generated suggestions did not make them faster, but did improve their self-reported confidence and changed the label distribution toward the LLM’s biases.** This is the automation-bias failure mode, and it’s the precise thing that makes a gold set unreliable.

**For your pilot: don’t pre-label the gold set with an LLM at all on the first pass.** This is the strongest way to keep your gold set independent of the pipeline you’re trying to evaluate. If your gold set is contaminated with the pipeline’s biases (because you reviewed pipeline output and “corrected” it), you’ll measure the pipeline against itself — recall and precision will both look spuriously high.

**A defensible hybrid for the second pass (optional):** after Phase 4 is complete and frozen as `gold_v1.0`, run your pipeline against the same chunks. Compare pipeline output to gold. For every disagreement:

1. If the pipeline found a triple that’s not in gold but is genuinely valid → it’s a recall miss in your gold (you missed it). Add it to `gold_v1.1` with a note.
1. If the pipeline found a triple that’s not in gold and shouldn’t be → keep it out of gold. This becomes a real precision failure.
1. If the gold has a triple the pipeline missed → recall failure of the pipeline. Stays in gold.

This is a careful, after-the-fact validation pass. It’s not LLM-assisted annotation. The crucial property: by the time you look at pipeline output, your gold set is already independently constructed and frozen.

If you absolutely must use LLM-assisted pre-labeling for time pressure, use the workflow from the SCICERO knowledge graph validation work: route the LLM’s *low-confidence* triples to human review first (capability-based partitioning), and **only let the LLM auto-accept triples the LLM rates ≥95% confidence**. Even then, sample the LLM’s auto-accepts at 10% for human spot-check, because confidence calibration is the LLM’s weakest property.

### H.5 Common failure modes in gold-set construction

Six pitfalls I’d watch for, in rough order of how often they bite:

**1. Selection bias toward easy cases.** When sampling chunks, you instinctively pick examples where the triples are “obvious.” This biases the gold set toward cases your pipeline will trivially handle, hiding the failures that matter. Mitigation: the stratified sampling in Phase 2 (60/25/15 split), and explicitly seeking out 5–10 chunks you expect to be hard.

**2. Predicate skew.** Your top-3 predicates dominate the corpus and end up overwhelming the gold set, making the eval F1 a near-pure measure of those three predicates’ performance. Mitigation: cap each predicate at 15–20% of the gold-set triples. If `acquirer` would naturally produce 40 triples, sample 25 and balance with rarer predicates.

**3. Annotator drift over time.** Your interpretations on Tuesday don’t match your interpretations on Friday. The 24-hour intra-annotator check in Phase 3 catches this; the periodic re-reading of guidelines in Phase 4 prevents it from compounding. PICKLE made this their central methodology for a reason.

**4. Annotating “what the pipeline should produce” rather than “what’s actually in the text.”** This is the most insidious failure. Your mental model of the pipeline becomes the implicit ground truth, and you score the pipeline as good because you’ve been training on its outputs. Mitigation: never look at pipeline outputs while annotating Phase 4; if you’re using the H.4 hybrid, only do it after `gold_v1.0` is frozen.

**5. Skipping negative space.** A gold set without explicit `negative_space` entries can only measure recall, never precision. Your pipeline can extract garbage from negative-space chunks and the metric won’t fire. Mitigation: 15% of chunks should be deliberately negative-space, and every chunk’s JSON should have a `negative_space` field even if it’s empty.

**6. No span linking.** Triples without character-level provenance are unverifiable by AEVS-style restoration. Your gold set must support the same provenance contract you’re going to ask the pipeline to support, or you can’t measure provenance quality at all. Mitigation: the anchor-first JSON structure from H.3 — every triple element points at an anchor with a span.

### H.6 Tooling — what to actually use to build this

For 120–150 triples by a single annotator, you have three tool tiers:

**Tier 1 (recommended for your case): Doccano or Prodigy + a custom JSON exporter.**

- **Doccano** (open-source, MIT license) supports relation extraction with custom labels and produces JSONL output. Run it locally in Docker (`docker run -p 8000:8000 doccano/doccano`) or on a small Azure VM. Configure it with your entity types and predicate set; annotate; export; transform to the H.3 schema with a 30-line Python script.
- **Prodigy** (commercial, ~$390 one-time) has stronger ergonomics for relation annotation, includes active learning, and the Prodigy Relations recipe is purpose-built for triplet annotation. Worth it if you’ll build multiple gold sets.

Either tool gets you span-linked annotation natively, which is what you want. The post-export transformation step is where you bind triples to anchors and add the qualifiers/IRIs/notes that aren’t first-class in either tool.

**Tier 2: INCEpTION** (free, JVM-based, used by PICKLE). More feature-rich than Doccano — supports complex multi-layer annotation, automation, and curation workflows for IAA. Heavier to set up but the right call if you ever scale to multiple annotators.

**Tier 3: Just write JSON in VS Code.** For 120–150 triples this is genuinely viable. Open the chunk text in one pane, write the JSON in the other, use a JSON Schema for validation. The advantage: zero tooling overhead, full control of the output format. The disadvantage: span character offsets become a manual chore. I’d only recommend this if you’re doing 50 triples or fewer.

**Avoid:** browser-based commercial annotation platforms that don’t let you export the underlying data structure freely. You’ll be locked into their schema and unable to add the qualifier / negative-space / provenance fields you need.

### H.7 What the eval harness does with this

The gold set is read by Notebook 4 (from Part G.3). The harness produces three classes of metric:

**Triple-level metrics** (the headline numbers):

- **Strict precision/recall/F1** — exact match on `(subject_iri, predicate_iri, object_iri)`. The hard baseline.
- **Lenient precision/recall/F1** — match if (a) the predicate IRI matches AND (b) the subject and object surface forms appear in the same anchors. Allows for entity-resolution differences without penalizing extraction.
- **Predicate-only F1** — was the right predicate identified? This isolates ontology-grounding quality from entity-resolution quality.

**Element-level metrics** (the diagnostics):

- **Anchor recall** — fraction of gold anchors the pipeline identified.
- **Span IoU** — when both gold and pipeline mark a span, how much do they overlap? AEVS-style provenance verification.
- **Type accuracy** — when a subject/object is identified, was its type right?

**Hallucination metrics** (the safety nets):

- **Negative-space violations** — count of pipeline-generated triples that contradict explicit `negative_space` entries.
- **Unsupported triples** — pipeline-generated triples whose elements don’t ground to any gold anchor and don’t restore via fuzzy match. These are the AEVS hallucination class.

Compute all of these per run, log to Application Insights as custom events, and gate deploys on the strict F1 staying within ±2 percentage points of the previous baseline. Promote the baseline only when a new prompt or model genuinely improves it for two consecutive nightly runs.

### H.8 The 3-day timeline for a solo annotator

This is what I’d actually plan for. Hours are focused-work hours, not wall-clock.

**Day 1 (4–6 hours):**

- Phase 1 scope definition — 2 hours.
- Phase 2 sampling — 1 hour.
- Phase 3 pilot annotation, round 1 (5 chunks) — 1.5 hours.
- Guideline updates — 0.5–1 hour.

**Day 2 (4–6 hours):**

- Phase 3 pilot, round 2 — re-annotate the same 5 chunks fresh, compute F1, refine guidelines — 2 hours.
- Phase 3 pilot, round 3 (5 new chunks under updated guidelines) — 1.5 hours.
- Begin Phase 4 — annotate 10–15 chunks — 1.5 hours.
- Refresh guidelines from questions log — 30 min.

**Day 3 (4–6 hours):**

- Phase 4 — annotate remaining 25–35 chunks — 3–4 hours, with breaks.
- Phase 5 adjudication — 1 hour.
- Freeze, version, export to Turtle and JSON, hand to eval harness — 30 min.

The Turtle export is what gets loaded into Neo4j via n10s alongside your pipeline outputs. The JSON export is what the eval harness compares pipeline runs against. Both come from the same source-of-truth chunk JSONs, generated by a Python script in the gold-set directory.

After this, every prompt iteration on the pipeline is a 5–10 minute eval against the frozen gold set. That speedup is what compounds over the rest of the pilot.

### H.9 Sources for this section

- Manica et al., *PICKLE: a gold standard entity and relation corpus for the molecular plant sciences*, in silico Plants, 2024. Iterative-guideline-refinement methodology, 250 abstracts, IAA target 0.6. https://academic.oup.com/insilicoplants/article/6/1/diad021/7413143
- Kilicoglu et al., *Constructing a semantic predication gold standard from the biomedical literature*. Multi-phase annotation, IAA progression 0.415 → 0.536 with iterative guidelines, lessons on conceptual annotation difficulty. https://pmc.ncbi.nlm.nih.gov/articles/PMC3281188/
- D’Souza & Auer, *Sentence, Phrase, and Triple Annotations* (NLPCONTRIBUTIONGRAPH), arXiv:2010.04388. The 22.31% triple-level intra-annotator F1 finding — the sobering datum that makes the protocol necessary.
- Schroeder, Roy & Kabbara, *Just Put a Human in the Loop? Investigating LLM-Assisted Annotation for Subjective Tasks*, MIT, arXiv:2507.15821. Pre-registered evidence on automation bias from LLM-suggested labels.
- *A human-LLM collaborative annotation approach for screening articles on precision oncology RCTs*, PMC 2025. Selective-verification workflow that reduces manual annotation 80%. https://pmc.ncbi.nlm.nih.gov/articles/PMC12481989/
- *Knowledge graph validation by integrating LLMs and human-in-the-loop* (SCICERO), ScienceDirect 2025. Capability-based partitioning between LLM and human validators — high-support to LLM, low-support to human.
- Cleverx, *Annotator Agreement Metrics*. Onboarding-gate thresholds, interleaved gold monitoring at 5–10%, calibration timeline. https://cleverx.com/blog/annotator-agreement-metrics
- Atlan, *Data Labeling for LLMs: Annotation Methods, Quality & Governance*, 2026. Hybrid pre-labeling guidance, automation-bias warnings.

-----

## Part I. Azure AI Search for the Combined TrustGraph + ODKE+ Workflow

Part F covered Azure AI Search’s two structural roles (ontology index, document/chunk index) and Part G placed it in the pilot architecture. This part ties them together for the *combined* methodology specifically — the version where TrustGraph slicing handles retrieval, ODKE+ handles grounding and corroboration, and the two share an Azure-native substrate.

The framing: **Azure AI Search is the only Azure-native service that does double duty for both methodologies.** TrustGraph wants graph-aware vector retrieval over the ontology; ODKE+ wants per-type predicate snippets and few-shot example retrieval; both want hybrid (BM25+vector) search with type filters. AI Search handles all of these on one product, one billing surface, one auth surface — but only if you set up the indices correctly. Most pilots underuse it because they treat it as a vector database when it’s actually a hybrid search engine with three retrieval primitives that compose.

### I.1 The four jobs AI Search does in a combined pipeline

In a combined TrustGraph + ODKE+ workflow, AI Search ends up doing four distinct jobs. Each one has a different index design and a different query pattern. Conflating them is the most common architectural mistake — you end up with one bloated index that’s mediocre at all four jobs instead of four focused indices that each do one job well.

```
┌──────────────────────────────────────────────────────────────────┐
│  Job 1: TrustGraph slicing — ontology-predicates index            │
│  ───────────────────────────                                     │
│  Per-chunk: retrieve relevant predicates from the OWL ontology   │
│  Used by:   the slicing step (pre-extraction)                    │
│  Query type: hybrid + multi-view (HyDE + surface + type-filter)  │
└──────────────────────────────────────────────────────────────────┘
                                ▼
┌──────────────────────────────────────────────────────────────────┐
│  Job 2: TrustGraph slicing — ontology-classes index               │
│  ───────────────────────────                                     │
│  Per-chunk: retrieve relevant classes for type detection         │
│  Used by:   anchor discovery, class assignment                   │
│  Query type: hybrid + parent/child traversal (via OData filter)  │
└──────────────────────────────────────────────────────────────────┘
                                ▼
┌──────────────────────────────────────────────────────────────────┐
│  Job 3: ODKE+ few-shot retrieval — document-chunks index          │
│  ───────────────────────────                                     │
│  Per-chunk: retrieve similar previously-validated chunks         │
│  Used by:   in-context example assembly for the extractor prompt │
│  Query type: hybrid + extraction_status filter                   │
└──────────────────────────────────────────────────────────────────┘
                                ▼
┌──────────────────────────────────────────────────────────────────┐
│  Job 4: ODKE+ canonicalization — entity-aliases index             │
│  ───────────────────────────                                     │
│  Per-extracted-entity: find existing canonical IRI if any        │
│  Used by:   entity resolution / linking step                     │
│  Query type: hybrid + type filter, top-1 selection               │
└──────────────────────────────────────────────────────────────────┘
```

Four indices, all hosted on the same AI Search service. Same auth, same monitoring, same billing. The cost of running four indices is barely higher than running one, because AI Search prices per service-tier, not per index. The architectural question isn’t “can I afford four indices?” but “am I getting the lift from each of the four jobs that justifies designing the index?”

For a pilot, **Jobs 1 and 3 are mandatory** — they’re what make the combined methodology work at all. Jobs 2 and 4 are optional optimizations you add once Jobs 1 and 3 are stable.

### I.2 Job 1: ontology-predicates index (the heart of TrustGraph slicing)

This is the index that, more than anything else, makes the TrustGraph methodology work in Azure. Get this one right and the rest of the pipeline benefits compound. Get it wrong and the slice-coverage problem from Part D bites you on every chunk.

Schema (from Part F.2, with the additions specific to TrustGraph methodology):

```
ontology-predicates index
├─ id                     : key (the predicate IRI)
├─ namespace              : filterable (sem | wdt | myorg | iptc | schema)
├─ canonical_name         : searchable, retrievable
├─ aliases                : Collection(String), searchable
├─ description            : searchable, retrievable
├─ description_vector     : Collection(Single), HNSW, dim=3072
├─ usage_phrases_vector   : Collection(Single), HNSW, dim=3072
├─ domain_classes         : Collection(String), filterable
├─ range_classes          : Collection(String), filterable
├─ inverse_of             : retrievable
├─ subproperty_of         : Collection(String), filterable
├─ qualifiers             : Collection(String), retrievable
├─ frequency_in_kg        : Int32, filterable, sortable
├─ normalization_unit     : retrievable
├─ slice_serialization    : retrievable (the Format-3 compact form)
└─ updated_at             : DateTimeOffset, filterable
```

The two vector fields are deliberate. `description_vector` embeds the formal definition (“Property relating an organism to its date of birth”). `usage_phrases_vector` embeds 5–10 curated natural-language phrases that surface this predicate in real text (“was born in”, “born on”, “place of birth”). These match against different chunk content, and hybrid queries against both fields with RRF merging recover predicates that single-vector retrieval would miss. This is the structural answer to the asymmetric-embedding-spaces problem from Part D.

The query pattern is the multi-view retrieval from Part D.2 — three or four hybrid queries against this same index, each from a different angle (surface text, HyDE-generated descriptions, type-filtered, optionally inverse-phrased), then unioning by view-agreement count. This is the single biggest improvement you can make to your current pipeline.

**TrustGraph-specific touch you might not get from generic RAG examples:** this index isn’t just a static lookup. The `domain_classes`, `range_classes`, and `subproperty_of` fields make it a *graph-aware* retrieval source. A SPARQL-style traversal becomes an OData filter:

```python
# Find all predicates whose domain includes Organization,
# whose range includes Person, AND who are sub-properties of myorg:hasLeadership
filter = (
    "domain_classes/any(c: c eq 'Organization') and "
    "range_classes/any(c: c eq 'Person') and "
    "subproperty_of/any(p: p eq 'myorg:hasLeadership')"
)
```

That’s the TrustGraph-methodology pattern translated into AI Search idiom. Most people miss it because OData filter syntax doesn’t look like SPARQL, but it does the same job for the cases that matter at extraction time.

### I.3 Job 2: ontology-classes index (type detection and class hierarchy)

This is the second TrustGraph index, and the one most people skip in a pilot. You can run without it — fall back to a small LLM call for type detection per chunk — but if you have it, your slicing gets more precise on Jobs 1 and 3 because you know what entity types are in play before you retrieve.

Schema:

```
ontology-classes index
├─ id                     : key (the class IRI, e.g. sem:Actor)
├─ canonical_name         : searchable, retrievable
├─ aliases                : Collection(String), searchable
├─ description            : searchable, retrievable
├─ description_vector     : Collection(Single), HNSW
├─ parent_classes         : Collection(String), filterable (rdfs:subClassOf*)
├─ child_classes          : Collection(String), filterable
├─ instance_count         : Int32, filterable, sortable
├─ used_with_predicates   : Collection(String), filterable
└─ namespace              : filterable
```

Query pattern: at the start of each chunk, run anchor discovery (per AEVS) and use the entity surface forms to retrieve candidate classes. Take the top-3 most likely classes per anchor; pass them to the predicate slicing query in Job 1 as the type filter.

The `parent_classes` field enables hierarchical expansion — when a chunk surfaces “the FDA,” the type detection might land on `myorg:RegulatoryAgency`, but you also want predicates valid for the parent class `myorg:GovernmentBody`. One OData filter expression, no extra LLM calls. This is the Part D.4 hierarchical expansion pattern made concrete.

**Why this is optional in a pilot:** for a simple type system (~10–15 classes), a single small-LLM call per chunk does type detection well enough. The Job 2 index pays off when (a) your class hierarchy has multiple levels of `subClassOf`, (b) you have many classes (50+), or (c) you want type-detection latency under 100ms. Below that complexity, the small-LLM call is fine.

### I.4 Job 3: document-chunks index (ODKE+ few-shot retrieval)

This index is where ODKE+‘s methodology shines, and it’s the half of the pipeline that most pilots underbuild. The Papaluca et al. KaLLM 2024 result was clear: dynamic KB-context retrieval (their “0.5-shot” pattern) lifted small open-source LLMs to GPT-4 levels of extraction quality. The mechanism is exactly what this index serves.

Schema (from Part F.3, augmented for the combined pipeline):

```
document-chunks index
├─ chunk_id                  : key
├─ document_id               : filterable
├─ chunk_text                : searchable, retrievable
├─ chunk_text_vector         : Collection(Single), HNSW
├─ entity_types_present      : Collection(String), filterable
├─ predicates_extracted      : Collection(String), filterable
├─ extracted_triples         : Collection(Complex), retrievable
├─ extraction_status         : filterable (validated|pending|rejected)
├─ extraction_run_id         : filterable
├─ extractor_agent           : filterable (model + prompt hash)
├─ chunk_position            : Int64, sortable
├─ source_url                : retrievable
├─ created_at                : DateTimeOffset, filterable, sortable
└─ confidence_avg            : Double, filterable, sortable
```

Query pattern at extraction time:

```python
# Retrieve few-shot examples for the current chunk
results = chunks_client.search(
    search_text=current_chunk.text,
    vector_queries=[VectorizableTextQuery(
        text=current_chunk.text, k_nearest_neighbors=20,
        fields="chunk_text_vector"
    )],
    query_type=QueryType.SEMANTIC,
    semantic_configuration_name="chunks-semantic-config",
    filter=(
        f"extraction_status eq 'validated' "
        f"and document_id ne '{current_chunk.document_id}' "
        f"and entity_types_present/any(t: search.in(t, '{','.join(detected_types)}'))"
    ),
    top=10,
)
# Post-process: cap at 5 examples, enforce diversity (≤2 per dominant predicate)
```

The three filter clauses each do real work:

- `extraction_status eq 'validated'` — only retrieve from chunks whose triples passed grounding + corroboration. Otherwise you’re feeding the extractor noisy examples that compound errors.
- `document_id ne` — prevents leakage from the same document being processed. In-document phrasing repetition would inflate apparent quality without actually helping the extractor learn.
- `entity_types_present/any(...)` — prefer examples that share entity types with the current chunk. This is the Papaluca diversity rule applied at retrieval time.

**The bootstrapping pattern is the part that ties Job 3 to your overall workflow.** A fresh index has no validated chunks, so cold-start few-shot retrieval has nothing to retrieve. Three answers:

1. Seed with 50–200 hand-curated `(chunk, triples)` pairs marked `extraction_status='validated'`. This is the same gold set you built in Part H, doing double duty.
1. Promote chunks back to the index *automatically* after they clear the Grounder + Corroborator. The index grows organically as the pipeline runs.
1. Use a fallback prompt for the first N chunks that omits few-shot examples and leans more heavily on ontology grounding. Quality is lower at the start, expected, recoverable.

### I.5 Job 4: entity-aliases index (canonicalization and entity linking)

This is the index that gives you ODKE+-style canonicalization without rolling your own entity-linking service. It maps surface forms to canonical IRIs.

Schema:

```
entity-aliases index
├─ id                     : key (the canonical entity IRI, e.g. wd:Q312)
├─ canonical_label        : searchable, retrievable
├─ aliases                : Collection(String), searchable
├─ aliases_vector         : Collection(Single), HNSW
├─ entity_type            : filterable
├─ description            : searchable, retrievable
├─ namespace              : filterable
├─ frequency_in_kg        : Int32, sortable
└─ disambiguating_context : retrievable
```

Query pattern during the canonicalization step:

```python
# Canonicalize an extracted entity surface form
results = aliases_client.search(
    search_text=extracted_surface_form,
    vector_queries=[VectorizableTextQuery(
        text=extracted_surface_form, k_nearest_neighbors=5,
        fields="aliases_vector"
    )],
    filter=f"entity_type eq '{detected_type}'",
    top=5,
)
# If top hit's score is above threshold, use its canonical IRI
# Otherwise mint a new myorg: IRI and queue for human review
```

The `disambiguating_context` field is for ambiguous entities where the alias itself isn’t enough. “Apple” → wd:Q312 (the company) or wd:Q89 (the fruit)? The disambiguating context (“technology company headquartered in Cupertino”) gets concatenated to the alias text in the embedding to push the right one to the top.

**Where this index complements your Neo4j endgame:** Neo4j with n10s can do entity matching too, via Cypher queries against existing nodes. But Cypher doesn’t do vector search natively (Neo4j has vector indexes but they’re separate from the property indexes). AI Search does hybrid lexical + vector + filter in a single query, which is the right primitive for entity resolution against a long alias list. Use AI Search for the resolution decision, then write the canonicalized triple to Neo4j. This is the same pattern as Job 1 — let AI Search handle the retrieval, let Neo4j handle the storage.

### I.6 How the four jobs sequence in one extraction run

For a single chunk in your pipeline, AI Search gets called four times with different index targets and different query shapes:

```
Chunk arrives at the extraction step
         │
         ▼
[1] Anchor discovery (LLM agent)
         │
         ▼
[2] Type detection
    → AI Search: ontology-classes index    ← Job 2
    → returns top-N classes per anchor
         │
         ▼
[3] Slice retrieval
    → AI Search: ontology-predicates index ← Job 1 (multi-view, 3-4 calls)
    → union by view-agreement, take top-30
         │
         ▼
[4] Few-shot example retrieval
    → AI Search: document-chunks index     ← Job 3
    → filter to validated + different doc + matching types
         │
         ▼
[5] Open extraction (LLM agent with slice + few-shot examples)
         │
         ▼
[6] Per-extracted-entity canonicalization
    → AI Search: entity-aliases index      ← Job 4
    → for each entity surface form, find canonical IRI
         │
         ▼
[7] Per-triple grounding (LLM-as-judge, ODKE+ Grounder)
         │
         ▼
[8] Persist to Neo4j via n10s
         │
         ▼
[9] Promote validated chunk back to document-chunks index
    → AI Search write: document-chunks     ← closes the bootstrap loop
```

That’s roughly 6–8 AI Search calls per chunk. It sounds like a lot, but they’re all sub-100ms hybrid queries running against a managed service. The dominant cost in this sequence is still the LLM calls at steps 1, 5, and 7 — AI Search is doing the cheap, fast, deterministic work that lets the LLMs do less.

### I.7 What this means for the inversion question

In Part G’s discussion of the pipeline architecture, and in the inversion-leakage diagnostics from `inversion_diagnostics.py`, we treated the slice-then-extract-then-ground ordering as one of two valid options. The four-job picture clarifies *which* AI Search interactions are affected by that choice:

- **Job 1 (predicate slicing)** is the same regardless of ordering — it always runs before extraction. The inversion doesn’t change this; it just changes how heavily the slice’s output is constrained downstream.
- **Job 2 (class detection)** is also unaffected — it’s a precondition for both Jobs 1 and 3.
- **Job 3 (few-shot retrieval)** is *more* important in the inverted ordering, because the few-shot examples are doing some of the work that anchor constraints would do in the canonical ordering. If your inverted pipeline is performing well, it’s probably because Job 3 is well-tuned.
- **Job 4 (canonicalization)** runs after extraction in both orderings, but in the inverted ordering it’s also pulling double duty as a *sanity check* on the extracted entities — if an entity can’t be canonicalized to anything, that’s a signal it might be a hallucination.

The diagnostics measure whether this composition is working. If Scenario A (slice leakage) fires, the issue is likely in Job 1 (slice retrieval is missing predicates). If Scenario B (predicate confusion) fires, Job 1 might be retrieving correct predicates but Job 3 isn’t providing enough disambiguating examples. If Scenario C (provenance fragility) fires, the issue is upstream of all four jobs — your anchor binding needs to move before extraction (canonical ordering for those predicates).

### I.8 The pragmatic build order for your pilot

You don’t need all four indices on day one. Build them in priority order:

1. **Week 1:** Job 1 (ontology-predicates). This is the highest-leverage index and the one that defines whether TrustGraph methodology works at all in your stack. Schema, indexer, multi-view query pattern, semantic ranker config.
1. **Week 2:** Job 3 (document-chunks). Mandatory for ODKE+ few-shot. Seed with the gold set from Part H. Wire up the post-validation promotion path.
1. **Week 3 (optional):** Job 4 (entity-aliases). Build this when your pilot starts producing duplicate entities and you need real canonicalization. Until then, mint `myorg:` IRIs liberally and clean up later.
1. **Week 4 (optional):** Job 2 (ontology-classes). Build this when (a) your class hierarchy has multiple `subClassOf` levels, or (b) your small-LLM type detection is becoming a latency bottleneck.

For a pilot at thousands of documents, Jobs 1 and 3 alone get you most of the way. The other two are optimizations.

### I.9 Single most common mistake

Almost every implementation makes the same mistake: **using one bloated index for multiple jobs.** The index ends up with vector fields for chunks, predicates, classes, and entity aliases all in one schema, with awkward `entity_kind` filter discriminators to route different queries to the right subset of documents.

Don’t do this. The schema for each job is different, the filter patterns are different, the embedding model might be different, and the indexer/refresh cadence is different (ontology updates weekly; chunks promoted continuously; entity aliases hand-curated). Four indices on one service is the right shape; one index doing four jobs is fragile.

The corollary: **don’t try to put your knowledge graph itself in AI Search.** AI Search is for retrieval against documents and curated reference data. The graph lives in Neo4j. The temptation is to dump all your triples into AI Search “for searchability”; resist it. Cypher against Neo4j is the right query primitive for the graph; AI Search is the right primitive for the four jobs above.

### I.10 Sources for this section

- Microsoft Learn, *Hybrid Search Overview* and *Semantic Ranking Overview*. The retrieval primitives this section composes (BM25 + vector + RRF + L2 reranker).
- Microsoft Learn, *Create a Hybrid Query*. `VectorizableTextQuery`, OData filter syntax, prefilter vs. postfilter semantics.
- TrustGraph documentation, *Ontology RAG: Schema-Driven Knowledge Extraction*. The slicing pattern Job 1 implements, with the `domain_classes`/`range_classes`/`subproperty_of` filter pattern as the AI Search analog of TrustGraph’s graph-aware retrieval.
- Khorshidi et al., *ODKE+*, Apple, 2025 (arXiv:2509.04696). Per-entity-type ontology snippet pattern (Job 1’s offline-cached form) and corroborator’s role in Job 4’s canonicalization decision.
- Papaluca et al., *Zero- and Few-Shots Knowledge Graph Triplet Extraction with Large Language Models*, KaLLM 2024 (arXiv:2312.01954). The KB-context retrieval pattern Job 3 implements.
- Neo4j Labs, *neosemantics (n10s) User Guide*. The ingestion target for the AI-Search-mediated extraction pipeline.

-----

## Part J. Modular Ontologies and the Import Workflow

This part addresses the question: should you use a single ontology to generate the knowledge graph, or complementary ontologies that join later? The short answer is **complementary ontologies**, but *how* you compose them determines whether you end up with an integration win or a coordination nightmare. This part lays out the design pattern and the concrete import workflow that operationalizes it.

### J.1 The single-ontology fantasy

There’s a recurring temptation in KG work to build (or adopt) one comprehensive ontology that “covers everything.” Sometimes this looks like adopting a single upper ontology (BFO, DOLCE, Cyc); sometimes it looks like extending a single domain ontology (just SEM, just schema.org) with everything you need; sometimes it looks like rolling your own from scratch.

This nearly always disappoints, for three structural reasons:

**1. Ontologies are scoped to the problems their designers cared about.** SEM is excellent at events, actors, places, times, and conflicting viewpoints — because van Hage et al. designed it for the historical and maritime domains where attribution is a first-class concern. SEM is *not* good at media metadata (publication dates, authors, rights), because that wasn’t its concern. IPTC’s rNews/SNaP is the inverse: superb at media metadata, weak on event semantics. Trying to use just one of them for news work means you’re either forcing the wrong vocabulary onto half your data or writing custom predicates to fill the gaps. The custom predicates are the early symptoms of “I should have used a complementary ontology.”

**2. A single big ontology becomes unworkable for LLM extraction.** This is the practical constraint that defeats most monolithic approaches. The TrustGraph slicing techniques in Part D exist *because* even a moderately-sized ontology doesn’t fit cleanly in a prompt. A single comprehensive ontology means every slice retrieval has more candidates to sift through, more disambiguation to do, more chances for the wrong predicate to win the cosine-similarity contest. Modular ontologies, queried selectively, give you tighter slices.

**3. You inherit obligations that don’t apply.** Adopting an ontology means adopting its modeling commitments. SEM has the `accordingTo` viewpoint mechanism, which is brilliant for news, but it carries a particular philosophy about how attribution works that may not fit, say, your internal HR records. Forcing one ontology over disparate data types creates rounding errors at every junction.

The successful pattern in the literature (and in production systems) is the opposite: **a small federation of complementary ontologies, each authoritative for its own slice of the domain, with explicit alignment at the seams.** This is sometimes called the *modular ontology* pattern, and it’s what Wikidata does, what schema.org does, what NCBO BioPortal aggregates, and what the Linked Open Data cloud is built on.

### J.2 The six ontology roles for your news/SEM domain

For your specific situation (news/media, SEM-aligned, Neo4j endgame), the natural decomposition is into six roles. Each role is filled by a different ontology, and each ontology contributes a different “shape” of triple to the graph. The original four roles (event semantics, domain content, document metadata, provenance) are extended with two geospatial roles that handle place structure and place typing — without these, place handling collapses into either a flat string or an under-specified subset of one of the other roles.

```
┌─────────────────────────────────────────────────────────────────┐
│  Role A: Event semantics                                         │
│  ────────────────────────                                       │
│  What:  How events are structured (actors, places, times,        │
│         roles, viewpoints, sub-events)                           │
│  Who:   SEM (Simple Event Model)                                 │
│  Yields:  the event-shaped backbone of the graph                 │
└─────────────────────────────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Role B: Domain content                                          │
│  ──────────────────────                                         │
│  What:  Domain-specific predicates that describe substantive     │
│         claims (acquired, hasCEO, ruled, signed, etc.)           │
│  Who:   Wikidata properties (wdt:) + your `myorg:` namespace     │
│  Yields:  the content edges between entities                     │
└─────────────────────────────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Role C: Document metadata                                       │
│  ──────────────────────────                                     │
│  What:  Publication metadata about the source (date published,   │
│         author, headline, news category, rights)                 │
│  Who:   schema.org NewsArticle + IPTC rNews/NewsCodes            │
│  Yields:  the source-document attributes                         │
└─────────────────────────────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Role E: Spatial structure                                       │
│  ─────────────────────────                                      │
│  What:  How places are geometrically represented and related     │
│         (Feature/Geometry, WKT serialization, sfWithin/sfCon-    │
│         tains/sfIntersects topological relations)                │
│  Who:   OGC GeoSPARQL 1.1                                        │
│  Yields:  the spatial backbone — geometries, containment chains, │
│         and queryable spatial relationships                      │
└─────────────────────────────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Role F: Place typing                                            │
│  ──────────────────                                             │
│  What:  What kind of place each place is (city / admin division /│
│         lake / mountain / etc.) using a stable feature taxonomy  │
│  Who:   GeoNames feature codes (gn: namespace, SKOS-encoded)     │
│  Yields:  type assertions on every place node, supporting        │
│         hierarchical filtering and gazetteer interoperability    │
└─────────────────────────────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Role D: Provenance and trust                                    │
│  ──────────────────────────                                     │
│  What:  Where each triple came from, who/what produced it, when, │
│         under what model and prompt                              │
│  Who:   PROV-O (W3C Provenance Ontology)                         │
│  Yields:  the lineage subgraph                                   │
└─────────────────────────────────────────────────────────────────┘
```

Three things to notice:

**These six roles don’t compete with each other.** SEM doesn’t try to express what schema.org expresses; PROV-O doesn’t try to model events; GeoSPARQL doesn’t try to enumerate event types or maintain a gazetteer of named places. They’re orthogonal because they describe orthogonal things. You’re not picking *which one is right*; you’re using each for what it’s authoritative for.

**Each role’s predicates have a distinct “shape” in the graph.** SEM predicates connect events to their participants. Domain predicates connect entities to other entities. Schema.org predicates connect documents to publication facts. GeoSPARQL predicates attach geometries to places and express topological relationships. GeoNames predicates classify places by feature type. PROV-O predicates connect everything to its lineage. When you visualize the graph in Neo4j, you can colour-code edges by source ontology and the structure becomes legible — events cluster around their actors, documents cluster around their publishers, places cluster around their containing administrative divisions, and the PROV-O subgraph hangs underneath everything.

**Roles E and F are typically lazy-populated.** Where Roles A–D fire on every chunk, the spatial roles often run as a *post-extraction enrichment step* rather than a slicing-time concern. The extractor identifies the place; the canonicalization step (AI Search Job 4) links it to a GeoNames URI and Wikidata QID; a deterministic enrichment step then attaches the GeoSPARQL geometry and the GeoNames feature-code typing from the gazetteer. The LLM is not asked to invent geometries — it’s asked to identify places, which the gazetteer then enriches. This is cheaper than treating geospatial as a first-class extraction concern and avoids LLM hallucination of coordinates.

This decomposition is what’s already implicit in the SEM-based annotation guidelines from `annotation_guidelines_news_sem.md`. The guidelines treat SEM as the event backbone, Wikidata properties as the canonical content predicates, schema.org/IPTC as the metadata layer, GeoNames identifiers (where mentioned) as the place authority, and they’ve been building toward PROV-O as the lineage layer throughout this addendum. You’re already doing this — what’s worth doing now is making the modularity explicit so you can reason about it deliberately.

### J.3 The two patterns for combining ontologies

Two recognized patterns for federating modular ontologies, and the choice affects how your pipeline operates.

**Pattern 1: Ontology Design Patterns (ODP) approach.** Each ontology stays in its own namespace, and you compose them at extraction time. SEM contributes event triples; schema.org contributes article triples; your `myorg:` namespace contributes domain predicates; GeoSPARQL contributes spatial-structure triples; GeoNames contributes place-typing triples; PROV-O contributes lineage. The triples coexist in the graph by virtue of sharing entity IRIs — Tim Cook (`wd:Q265852`) appears in event triples, in content triples, and in metadata triples; Mekelle (`wd:Q189831` ↔ `gn:444179`) appears in event triples (as a place an event occurred at), in spatial-structure triples (with its geometry and topological containment), and in place-typing triples (as a `gn:P.PPLA`). **The IRI is the join key.**

This is the pattern Wikidata uses internally and what your pipeline is naturally headed toward. Strength: each ontology stays clean and authoritative. Weakness: you need to track which namespace contributes what, and you need explicit alignment when two ontologies model the same thing slightly differently.

**Pattern 2: Mediator / upper-ontology approach.** A single upper ontology (BFO, DOLCE, sometimes a custom one) acts as a unifying schema, and the domain ontologies are aligned to it via `rdfs:subClassOf` and `rdfs:subPropertyOf` relationships. Queries traverse the unification layer to retrieve from any of the underlying ontologies uniformly.

This is what large biomedical KGs do. For news/media at pilot scale, it’s overkill. The unification layer adds complexity without buying you much because you’re not querying across hundreds of ontologies — you’re using four. Skip Pattern 2 for your situation; it’s the wrong tool at this scale.

So: **Pattern 1, with deliberate alignment work at the seams.**

### J.4 Where the seams are

Four specific places where your six ontologies need to be aligned:

**Seam 1: SEM events ↔ flat domain predicates.** “Senate confirmed Doe” can be modeled as a SEM event with a confirmation event-type, the Senate as an actor with a confirmer role, Doe as an actor with a confirmee role — *or* as a single flat predicate `(USsenate, myorg:confirmed, JaneDoe)`. Which do you do?

The guidance from your annotation guidelines (Section 4.8) is correct: model events as events when there’s anything dateable, place-able, attributable, or sub-eventable. Model as flat domain predicates only when there’s literally nothing to attach to the event identity beyond the bare relation. In practice for news, **most things become events**, with a small set of stable-property predicates (`myorg:headquarteredIn`, `wdt:P39 positionHeld`) staying flat. The seam is just discipline — your guidelines decide which predicates “promote” to event structure.

**Seam 2: Domain entities ↔ Wikidata canonical IRIs.** When your extractor produces `(myorg:AcmeCorp, myorg:acquired, myorg:Initech)`, but Acme is actually `wd:Q4830453` in Wikidata, you’ve got drift. The Wikidata-aligned IRI should win whenever there’s a canonical match. The Job 4 entity-aliases index from Part I handles this — every extracted entity goes through canonicalization; if it matches a Wikidata QID at high confidence, the triple is rewritten with the Wikidata IRI before persistence.

**Seam 3: Document IRIs ↔ extracted-fact IRIs.** Schema.org’s `schema:NewsArticle` triples describe the article; your domain triples describe what the article is *about*; PROV-O triples link them. The seam is `prov:wasDerivedFrom` — every extracted-fact entity has a `prov:wasDerivedFrom` chain back to the document IRI that schema.org/rNews uses. PROV-O *is* the alignment mechanism here; no additional work is needed.

**Seam 4: Place IRIs ↔ Wikidata QIDs ↔ GeoNames URIs ↔ GeoSPARQL geometries.** This is the geospatial-specific seam, and it has more moving parts than the others because three different identifier systems can refer to the same place. The convention:

- A place node carries `owl:sameAs` links to *both* its Wikidata QID *and* its GeoNames URI when both exist. Most prominent places have both; the `owl:sameAs` chain lets either lookup path resolve to the same node.
- The place node carries a single `geo:hasGeometry` triple pointing to a Geometry node with WKT serialization. The geometry comes from whichever gazetteer the canonicalization step matched against (GeoNames or Wikidata’s coordinate-location property).
- The place node carries `gn:featureCode` for its GeoNames feature classification, and one or more `rdf:type` assertions for its broader categorization (`sem:Place`, `geo:Feature`, and the specific GeoNames feature class).
- Topological containment (`geo:sfWithin`) chains follow the GeoNames administrative hierarchy by default. Mekelle within Tigray within Ethiopia is three triples, all `geo:sfWithin`, all derived deterministically from the GeoNames hierarchy at canonicalization time.

The LLM is not asked to produce any of this. The extractor identifies “Mekelle” as a place mention; the canonicalization step (Job 4) resolves it to the place node; the post-extraction enrichment step attaches geometry, feature code, containment chain, and `sameAs` links from the gazetteer. This is what makes Roles E and F cheap to add — the LLM does only what it’s good at (entity recognition) and the gazetteer does the rest deterministically.

### J.5 A worked example: one chunk, six ontologies

> Source chunk (synthetic): “Acme Corp acquired Initech in 2019 for $2.4 billion. The deal was led by Acme’s CFO Sarah Chen and finalized at a meeting in Boston, Massachusetts.”

```turtle
@prefix sem:    <http://semanticweb.cs.vu.nl/2009/11/sem/> .
@prefix prov:   <http://www.w3.org/ns/prov#> .
@prefix schema: <https://schema.org/> .
@prefix wd:     <http://www.wikidata.org/entity/> .
@prefix wdt:    <http://www.wikidata.org/prop/direct/> .
@prefix iptc:   <http://cv.iptc.org/newscodes/mediatopic/> .
@prefix geo:    <http://www.opengis.net/ont/geosparql#> .
@prefix gn:     <http://www.geonames.org/ontology#> .
@prefix owl:    <http://www.w3.org/2002/07/owl#> .
@prefix :       <https://myorg.example/> .

# ─── Role A: SEM event structure ─────────────────────────────
:event_acmeAcquireInitech a sem:Event ;
    sem:eventType :Acquisition ;
    sem:hasActor :AcmeCorp, :Initech ;
    sem:hasPlace :place_Boston ;
    sem:hasTime "2019"^^xsd:gYear ;
    sem:accordingTo :article_001 .

:event_acmeAcquireInitech sem:hasActor [
    sem:roleType :Acquirer ; a :AcmeCorp ] .
:event_acmeAcquireInitech sem:hasActor [
    sem:roleType :Acquiree ; a :Initech ] .

# ─── Role B: Domain content (Wikidata + myorg) ──────────────
:AcmeCorp a wd:Q4830453 ;            # business
    :acquired :Initech .             # bare flat fact for fast queries

wd:Q265852_SarahChen wdt:P39 :role_CFO_Initech .
:role_CFO_Initech a wd:Q484876 ;     # CFO
    :employer :Initech .

:event_acmeAcquireInitech :monetaryAmount "2400000000"^^xsd:decimal ;
    :currency wd:Q4917 .              # USD

# ─── Role C: Document metadata (schema.org + IPTC) ──────────
:article_001 a schema:NewsArticle ;
    schema:headline "Acme to Acquire Initech in $2.4 B Deal" ;
    schema:datePublished "2026-05-04"^^xsd:date ;
    schema:author wd:Q190685 ;        # Reuters
    schema:about :AcmeCorp, :Initech ;
    schema:articleSection iptc:20000170 .   # corporate-strategy

# ─── Role E: Spatial structure (GeoSPARQL) ──────────────────
:place_Boston a sem:Place, geo:Feature ;
    rdfs:label "Boston"@en ;
    owl:sameAs wd:Q100 ;                                      # Wikidata
    owl:sameAs <https://sws.geonames.org/4930956/> ;          # GeoNames
    geo:hasGeometry [
        a geo:Geometry ;
        geo:asWKT "POINT(-71.0589 42.3601)"^^geo:wktLiteral
    ] ;
    geo:sfWithin :place_Massachusetts .

:place_Massachusetts a sem:Place, geo:Feature ;
    rdfs:label "Massachusetts"@en ;
    owl:sameAs wd:Q771 ;
    owl:sameAs <https://sws.geonames.org/6254926/> ;
    geo:sfWithin :place_USA .

:place_USA a sem:Place, geo:Feature ;
    rdfs:label "United States"@en ;
    owl:sameAs wd:Q30 ;
    owl:sameAs <https://sws.geonames.org/6252001/> .

# ─── Role F: Place typing (GeoNames feature codes) ──────────
:place_Boston a gn:P.PPLA ;          # seat of first-order admin division
    gn:countryCode "US" ;
    gn:parentFeature <https://sws.geonames.org/6254926/> .   # Massachusetts

:place_Massachusetts a gn:A.ADM1 ;   # first-order admin division (state)
    gn:countryCode "US" ;
    gn:parentFeature <https://sws.geonames.org/6252001/> .

:place_USA a gn:A.PCLI ;             # independent political entity
    gn:countryCode "US" .

# ─── Role D: PROV-O lineage ─────────────────────────────────
:event_acmeAcquireInitech prov:wasGeneratedBy :extraction_act_42 .
:extraction_act_42 a prov:Activity ;
    prov:used :chunk_017 ;
    prov:wasAssociatedWith :odke_extractor_v3 .
:chunk_017 prov:wasDerivedFrom :article_001 .   # ties Roles C and D

# Spatial enrichment came from a separate, deterministic activity
:place_Boston prov:wasGeneratedBy :enrichment_act_43 .
:enrichment_act_43 a prov:Activity ;
    prov:used <https://sws.geonames.org/4930956/> ;
    prov:wasAssociatedWith :geonames_enrichment_v1 .
```

Six things to notice:

**The six ontologies don’t conflict.** Each contributes triples about a different dimension of the same fact. Loaded into Neo4j via n10s, this becomes a graph where you can pivot between event-shaped queries, domain-content queries, document-metadata queries, spatial-containment queries, place-type queries, and lineage queries with the same Cypher engine.

**Wikidata IRIs are the join keys for entities; gazetteer URIs are the join keys for places.** `wd:Q265852` (Sarah Chen) appears in the SEM role triple. `wd:Q100` (Boston) and `<https://sws.geonames.org/4930956/>` are linked via `owl:sameAs`, so either lookup path resolves to the same place node. Every other ontology references the same IRI; the graph naturally connects without additional join logic.

**The seams show up explicitly.** Seam 1 (SEM event structure) is the `sem:Event` block. Seam 2 (canonical entities) is the use of `wd:Q4830453` for Acme rather than minting `myorg:AcmeCorp`. Seam 3 is the `prov:wasDerivedFrom :article_001` line that bridges schema.org and PROV-O. Seam 4 (geospatial) is the cluster of `owl:sameAs`, `geo:hasGeometry`, `geo:sfWithin`, and `gn:featureCode`/`gn:parentFeature` triples on the place nodes.

**The spatial enrichment has its own PROV-O activity.** `:enrichment_act_43` records that the geometry and feature code came from the GeoNames gazetteer (a separate, deterministic step), not from the LLM extractor. This separation matters for audit: if the geometry is wrong, you trace the failure to the gazetteer and not to the language model.

**Some predicates intentionally appear in multiple roles.** The acquisition appears as both an event (with full event structure for downstream querying) and as a flat predicate `(AcmeCorp, :acquired, Initech)` for fast existence queries. Both are correct; they serve different query patterns. The flat predicate is `subPropertyOf` the event-bearing relation, so OWL inference can derive one from the other. The same dual-encoding pattern doesn’t apply to places — there, the structured form (with geometry and containment) is the only form, because flat string-valued places are not queryable.

**Loaded into Neo4j, this becomes labelled property-graph nodes and edges.** The `sem:Event` becomes a node with label `:Event`; `sem:hasActor` becomes edges typed `HAS_ACTOR`; place nodes get labels `:Place`, `:Feature`, and `:P_PPLA`; the `geo:sfWithin` chain becomes traversable edges typed `SF_WITHIN` that support Cypher path queries like `MATCH (e:Event)-[:HAS_PLACE]->(:Place)-[:SF_WITHIN*]->(country:Place {label: "Ethiopia"})`. The PROV-O triples become a parallel subgraph that Cypher queries can traverse alongside the content graph.

### J.6 What modularity changes about your AI Search indices

The modular-ontology approach changes some things about the AI Search indices from Part I, in ways worth being deliberate about:

**Job 1’s ontology-predicates index should index all six ontologies’ predicates in one index, with `namespace` as a filter field.** The schema in Part I.2 already has this — the `namespace` field discriminates SEM vs. Wikidata vs. schema.org vs. IPTC vs. GeoSPARQL vs. GeoNames vs. myorg. The benefit: a single slicing query can retrieve from all six ontologies simultaneously, ranked together by relevance to the chunk. The pipeline doesn’t need to know which ontology a predicate “belongs to” until it’s writing the triple to Neo4j.

The geospatial predicate set is small (~10 predicates: `geo:hasGeometry`, `geo:asWKT`, `geo:sfWithin`, `geo:sfContains`, `geo:sfIntersects`, plus `gn:countryCode`, `gn:parentFeature`, `gn:featureCode`, `gn:name`). They fit in your slice budget without crowding out the other ontologies and they fire predictably when chunks contain place mentions.

**Job 2’s ontology-classes index works the same way.** SEM classes, schema.org classes, Wikidata classes, your `myorg:` classes, and the GeoSPARQL/GeoNames place-feature taxonomy all live together with `namespace` as the discriminator. Type detection retrieves from the union; a chunk’s detected types might span multiple ontologies (a place being annotated as `sem:Place`, `geo:Feature`, and `gn:P.PPLA` simultaneously).

**Job 4’s entity-aliases index gets a place-aware extension.** The schema from Part I.5 stays the same, but the index is populated from *both* Wikidata place items *and* the GeoNames gazetteer subset. The `disambiguating_context` field becomes especially valuable here — “Boston” might match `wd:Q100` (Massachusetts), `wd:Q2280` (Lincolnshire, England), or many smaller US towns; the disambiguating context (`gn:countryCode`, parent feature, population from gazetteer) breaks the tie at canonicalization time.

**The slicing query benefits from cross-ontology retrieval.** A chunk about “Acme acquired Initech in Boston” should retrieve `myorg:acquired`, `sem:eventType`, `sem:hasActor`, `sem:hasPlace`, `schema:about`, and `geo:sfWithin` all in the same slice. Multi-view retrieval naturally surfaces all of these because each ontology’s predicates have different surface phrasings — and the LLM extractor produces triples in all six namespaces from a single pass.

**The grounder doesn’t need to know about ontologies.** ODKE+‘s grounder sees a triple and asks “is this supported by the chunk?” — that question is ontology-agnostic. This is one of the reasons ODKE+ slots in cleanly downstream of TrustGraph slicing. The grounder *also* doesn’t need to verify the geospatial enrichment triples (geometry, containment, feature codes), because those weren’t produced by the LLM — they came from the gazetteer deterministically and don’t need source-text grounding.

### J.7 The concrete import workflow

This is the operational deliverable: a deterministic six-stage workflow that takes the six ontology sources from external locations (plus a GeoNames gazetteer subset for entity resolution), normalizes them, indexes them in AI Search, loads them into Neo4j as a metadata layer, and produces the alignment files that hold everything together.

```
┌─────────────────────────────────────────────────────────────────┐
│  Stage 1: Acquire upstream ontology sources                      │
│  ────────────────────────────────────────                       │
│  - SEM:        fetch sem.ttl from semanticweb.cs.vu.nl          │
│                (~70 KB, stable, version-pin and cache locally)  │
│  - schema.org: fetch schemaorg-current-https.ttl                │
│                (~5 MB, large, take a focused subset)            │
│  - IPTC NewsCodes: fetch newscodes SKOS Turtle from IPTC        │
│                (~3 MB, controlled vocabulary)                   │
│  - Wikidata properties: fetch pre-filtered subset               │
│                (~3,000 properties, see Feng et al. recipe)      │
│  - PROV-O:     fetch prov-o.ttl from W3C                        │
│                (~30 KB, stable, version-pin)                    │
│  - GeoSPARQL:  fetch geosparql-1.1 ontology from OGC            │
│                (~50 KB, stable, version-pin to v1.1)            │
│  - GeoNames feature codes: fetch GeoNames feature-code SKOS     │
│                vocabulary (~700 codes in the H/A/L/P/R/S/T/U/V  │
│                hierarchy, ~200 KB)                              │
│  - GeoNames gazetteer subset: fetch the GeoNames cities5000     │
│                + admin1 + admin2 + countries dumps from         │
│                download.geonames.org (~150 MB compressed)       │
│                — this is the *instance* data for entity         │
│                resolution, not the ontology itself              │
│  - myorg:      load from your source-controlled Turtle file     │
│                                                                 │
│  All sources land in ADLS at:                                   │
│    ontology/sources/{name}_{version}.ttl                        │
│    gazetteer/sources/geonames_{version}.tsv                     │
└─────────────────────────────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Stage 2: Normalize and subset                                   │
│  ────────────────────────                                       │
│  - For schema.org: extract only NewsArticle and its             │
│    transitive properties (~30 classes, ~50 properties)          │
│  - For IPTC NewsCodes: extract only the Media Topic vocabulary  │
│    (~1,200 SKOS concepts; skip subjects, locations, products)   │
│  - For Wikidata: keep only properties whose data type is        │
│    item/quantity/string/monolingual-text/point-in-time          │
│    (Feng et al. pre-filter, ~3,000 properties)                  │
│  - For SEM, PROV-O, GeoSPARQL, GeoNames feature codes, myorg:   │
│    no subsetting, use as-is (all are small and stable)          │
│  - For the GeoNames gazetteer dump:                             │
│      • parse cities5000.txt + admin1CodesASCII.txt +            │
│        admin2Codes.txt + countryInfo.txt                        │
│      • produce a single normalized JSONL file with one record   │
│        per place: {geonames_id, name, alt_names[], lat, lon,    │
│        feature_class, feature_code, country_code,               │
│        admin1_code, admin2_code, parent_geonames_id,            │
│        wikidata_qid (where derivable from cross-reference)}     │
│      • this becomes the source for both the entity-aliases      │
│        index (Job 4) and the post-extraction enrichment step    │
│  - Validate each ontology: parse with rdflib, check OWL         │
│    consistency. Validate gazetteer: row counts, lat/lon         │
│    bounds, no duplicate geonames_ids                            │
│                                                                 │
│  Output:                                                        │
│    ontology/normalized/{name}_{version}.ttl                     │
│    gazetteer/normalized/places_{version}.jsonl                  │
│  These are the canonical sources downstream stages consume.     │
└─────────────────────────────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Stage 3: Build the alignment file                               │
│  ──────────────────────────────                                 │
│  This is the file that ties the six ontologies together.        │
│  It's small (~300-700 triples) and version-controlled.          │
│                                                                 │
│  Four kinds of alignment triples:                               │
│                                                                 │
│  (a) Class equivalences (where two ontologies model the same    │
│      thing):                                                    │
│      sem:Actor   owl:equivalentClass schema:Person ,            │
│                                       schema:Organization .     │
│      sem:Place   owl:equivalentClass schema:Place ,             │
│                                       geo:Feature .             │
│                                                                 │
│  (b) Sub-property links (where a domain predicate is a more     │
│      specific case of a SEM or schema.org predicate):           │
│      myorg:acquirer     rdfs:subPropertyOf sem:hasActor .       │
│      myorg:headquarteredIn rdfs:subPropertyOf schema:location . │
│                                                                 │
│  (c) Predicate inverses across namespaces:                      │
│      myorg:acquired   owl:inverseOf myorg:acquiredBy .          │
│      schema:author    owl:inverseOf schema:contributorTo .      │
│                                                                 │
│  (d) Geospatial cross-references (mapping GeoNames feature      │
│      codes to broader class taxonomies):                        │
│      gn:P.PPL    rdfs:subClassOf wd:Q486972 .  # human settlement│
│      gn:A.PCLI   rdfs:subClassOf wd:Q3624078 . # sovereign state │
│      gn:A.ADM1   rdfs:subClassOf wd:Q10864048 .# first-order    │
│                                                  admin division │
│      gn:H.LK     rdfs:subClassOf wd:Q23397 .   # lake           │
│      (etc. — typically ~40 of these mappings cover 90% of       │
│      news-relevant places)                                      │
│                                                                 │
│  Output: ontology/alignment/alignment_v{N}.ttl                  │
│  Hand-curated initially; grows as you discover new seams.       │
│  Geospatial cross-references can be partially auto-generated    │
│  by querying Wikidata for "GeoNames feature code" properties.   │
└─────────────────────────────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Stage 4: Generate per-predicate enrichment + place records      │
│  ──────────────────────────────────────                         │
│  4a. For each predicate across all six ontologies, generate     │
│      the enriched record that AI Search indexes (Job 1).        │
│      ODKE+'s "Predicate 360" pattern from Part A.4.             │
│                                                                 │
│  For each predicate p:                                          │
│    record = {                                                   │
│      id: p.iri,                                                 │
│      namespace: extract_namespace(p.iri),                       │
│      canonical_name: p.label,                                   │
│      aliases: [p.label, ...synonyms_from_skos_altLabel],        │
│      description: p.rdfs_comment,                               │
│      domain_classes: walk_subClassOf(p.rdfs_domain),            │
│      range_classes:  walk_subClassOf(p.rdfs_range),             │
│      inverse_of: p.owl_inverseOf,                               │
│      subproperty_of: walk_subPropertyOf(p),                     │
│      qualifiers: lookup_in_alignment(p),                        │
│      slice_serialization: format_3_compact(p)                   │
│    }                                                            │
│    record.usage_phrases = small_llm.generate_phrasings(p)       │
│                                                                 │
│  4b. For each class across all six ontologies (including        │
│      GeoSPARQL classes and GeoNames feature-code classes),      │
│      generate the enriched class record (Job 2).                │
│                                                                 │
│  4c. NEW: For each place record in the gazetteer subset,        │
│      generate the entity-aliases record (Job 4):                │
│    place_record = {                                             │
│      id: "https://sws.geonames.org/{geonames_id}/",             │
│      canonical_label: place.name,                               │
│      aliases: [place.name, *place.alt_names],                   │
│      entity_type: "Place",                                      │
│      description: f"{feature_code} in {country_code}",          │
│      namespace: "gn",                                           │
│      disambiguating_context: f"in {parent_admin1_name}, "       │
│                              f"{country_name}",                 │
│      sameAs_wikidata: place.wikidata_qid (if present),          │
│      lat: place.lat, lon: place.lon,                            │
│      feature_code: place.feature_code                           │
│    }                                                            │
│      → these populate the place portion of the entity-aliases   │
│        index alongside Wikidata person/organization items       │
│                                                                 │
│  Output:                                                        │
│    ontology/enriched/predicates_v{N}.jsonl                      │
│    ontology/enriched/classes_v{N}.jsonl                         │
│    gazetteer/enriched/place_aliases_v{N}.jsonl                  │
└─────────────────────────────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Stage 5: Push to Azure AI Search                                │
│  ───────────────────────────────                                │
│  - Push enriched/predicates_v{N}.jsonl to                       │
│    ontology-predicates index (Job 1, Part I.2)                  │
│  - Push enriched/classes_v{N}.jsonl to                          │
│    ontology-classes index (Job 2, Part I.3)                     │
│  - Push gazetteer/enriched/place_aliases_v{N}.jsonl to          │
│    entity-aliases index (Job 4, Part I.5) — these populate      │
│    the Place entries alongside Wikidata person/org items        │
│  - Use the integrated vectorizer pointing at your Foundry       │
│    text-embedding-3-large deployment; vector fields populate    │
│    server-side                                                  │
│  - Use upsert keyed by IRI; old documents are atomically        │
│    replaced                                                     │
│  - Smoke-test: run 3-4 sample chunks through multi-view         │
│    retrieval; verify slices contain predicates from multiple    │
│    namespaces including geo: and gn: where places are mentioned │
│  - Smoke-test entity resolution: query for "Boston" with        │
│    entity_type='Place'; expect top hit to be wd:Q100 or         │
│    geonames:4930956 with high confidence                        │
└─────────────────────────────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Stage 6: Load to Neo4j as metadata layer                        │
│  ──────────────────────────────────────                         │
│  - Initialize n10s graph config (one-time, see Part G.5):       │
│      CALL n10s.graphconfig.init({                               │
│        handleVocabUris: 'SHORTEN',                              │
│        handleMultival: 'ARRAY',                                 │
│        handleRDFTypes: 'LABELS',                                │
│        keepLangTag: true                                        │
│      })                                                         │
│  - Configure namespace prefixes:                                │
│      CALL n10s.nsprefixes.add('sem',    'http://...sem/')       │
│      CALL n10s.nsprefixes.add('prov',   'http://www.w3.org/ns/prov#') │
│      CALL n10s.nsprefixes.add('schema', 'https://schema.org/')  │
│      CALL n10s.nsprefixes.add('wd',     'http://www.wikidata.org/entity/') │
│      CALL n10s.nsprefixes.add('wdt',    'http://www.wikidata.org/prop/direct/') │
│      CALL n10s.nsprefixes.add('iptc',   'http://cv.iptc.org/newscodes/mediatopic/') │
│      CALL n10s.nsprefixes.add('geo',    'http://www.opengis.net/ont/geosparql#') │
│      CALL n10s.nsprefixes.add('gn',     'http://www.geonames.org/ontology#') │
│  - Load each normalized ontology as a metadata layer:           │
│      CALL n10s.onto.import.fetch(                               │
│        '<adls_sas>/ontology/normalized/sem_v1.ttl', 'Turtle')   │
│      (repeat for schema.org subset, IPTC, PROV-O, GeoSPARQL,    │
│       GeoNames feature codes, myorg)                            │
│  - Load the alignment file the same way:                        │
│      CALL n10s.onto.import.fetch(                               │
│        '<adls_sas>/ontology/alignment/alignment_v1.ttl',        │
│        'Turtle')                                                │
│  - NEW: Create a Neo4j spatial point index on Place nodes for   │
│    fast geographic queries downstream:                          │
│      CREATE POINT INDEX place_location_idx                      │
│        FOR (p:Place) ON (p.location)                            │
│    (This requires Neo4j 5+; the index speeds up `point.distance`│
│    and bounding-box queries by ~100×.)                          │
│  - Verify with smoke tests:                                     │
│      MATCH (c:Class) RETURN c.uri, c.namespace LIMIT 20         │
│      MATCH (c:Class) WHERE c.namespace = 'gn'                   │
│        RETURN count(c)  // should be ~700                       │
│                                                                 │
│  At this point Neo4j knows the ontology metadata. When triples  │
│  start arriving from extraction (via n10s.rdf.import.fetch),    │
│  they connect to the metadata layer through type assertions.    │
│  When place enrichment triples arrive (geometry, sfWithin       │
│  chains, gn:featureCode), the spatial index makes them          │
│  efficiently queryable from Cypher.                             │
└─────────────────────────────────────────────────────────────────┘
```

The whole sequence runs as a single notebook (or a Foundry Prompt Flow batch job) in roughly 30–60 minutes for the volumes involved. Re-running it on an ontology refresh (weekly, or on-demand when `myorg:` predicates are added) is mechanical — bump the version number, re-run all six stages, atomically swap the AI Search indices, and the new ontology is live for the next extraction run.

**The post-extraction spatial enrichment step.** This is the runtime counterpart to the import workflow above and the place where Roles E and F actually get populated for each extracted event. It is not part of the import workflow itself but it depends on the import workflow having run successfully. The shape:

```
For each chunk that's been through extraction + grounding:
  For each :Place anchor in the accepted triples:
    1. Look up the place in entity-aliases (Job 4) by surface form
       + detected type. Returns gazetteer record or empty.
    2. If gazetteer match found:
        a. Add owl:sameAs link to wd:Q* (if Wikidata QID present)
        b. Add owl:sameAs link to <https://sws.geonames.org/{id}/>
        c. Add geo:hasGeometry pointing at a Geometry node with
           geo:asWKT "POINT(lon lat)"
        d. Add gn:featureCode for GeoNames feature classification
        e. Add gn:countryCode and gn:parentFeature
        f. Walk the parent chain and emit geo:sfWithin triples up to
           the country level (admin2 → admin1 → country)
        g. For Neo4j: also set the place node's `location` property
           to a point({longitude: lon, latitude: lat}) so the spatial
           index from Stage 6 can use it
    3. If no gazetteer match:
        a. Mint myorg:place_X with myorg:resolutionStatus 'unresolved'
        b. Queue for human review
    4. Record the enrichment as a separate prov:Activity:
        :place_X prov:wasGeneratedBy :enrichment_act_43
        :enrichment_act_43 prov:wasAssociatedWith :geonames_enrichment_v1
```

This step is **deterministic** (no LLM calls), **fast** (one AI Search lookup per place + a few hundred milliseconds of triple generation), and **independent of grounding** (no Grounder verification needed because the LLM didn’t produce these triples). It runs once per chunk after extraction completes, before the final n10s load to Neo4j. Place enrichment triples land in the same TTL output as the rest of the chunk’s triples, so the n10s load is unchanged.

### J.8 What modularity changes about ontology *building*

The competency-question-driven discovery from Part B is still the right approach, but it should run separately for each ontology you’re extending:

- **For your `myorg:` predicates:** run the Feng et al. pipeline on your corpus. Pre-filter Wikidata to its property catalog; for any candidate predicate that matches a Wikidata property, use the Wikidata IRI rather than minting a new one. This is what keeps your `myorg:` namespace small and focused.
- **For SEM:** don’t extend it. SEM is small and stable; the predicates you need (`sem:hasActor`, `sem:hasPlace`, etc.) are already there. Treat SEM as a fixed dependency.
- **For schema.org/IPTC:** extend cautiously. Schema.org has hundreds of properties; you only need a handful for news (`schema:headline`, `schema:datePublished`, `schema:author`, `schema:about`, `schema:articleSection`). Pick that handful, document them in your guidelines, and add new ones only when there’s clear corpus evidence.
- **For PROV-O:** never extend. PROV-O is W3C-standard and the whole point is that it’s interoperable. If you find yourself wanting to add a `myorg:wasReallyDerivedFrom` predicate, you’re modeling something PROV-O already has a way to express — find the standard pattern instead.
- **For GeoSPARQL:** never extend. Like PROV-O, GeoSPARQL is OGC-standard and the value is interoperability. The ~30 classes/properties cover everything you need for representing place geometry and topology in a news context. Adding `myorg:` spatial predicates would be reinventing what `geo:` already provides.
- **For GeoNames feature codes:** don’t extend the codes themselves (the H/A/L/P/R/S/T/U/V hierarchy is fixed by GeoNames and changing it would break interoperability with the gazetteer), but *do* extend the alignment file to add `rdfs:subClassOf` mappings between GeoNames feature codes and Wikidata classes when you encounter feature codes that aren’t yet mapped. These mappings are the seam (Stage 3 alignment kind d) that lets your Wikidata-typed entities and your GeoNames-typed places interoperate cleanly.
- **For the GeoNames gazetteer subset:** *do* refresh and extend. Start with cities5000 + admin1 + admin2 + countries (~100k places); add cities1000 if your news covers smaller places frequently. The trade-off is index size in AI Search — every additional gazetteer place is a new entity-aliases record. For a news pilot, the cities5000 baseline plus admin divisions covers ~95% of place mentions in international news.

The discipline here is what keeps the modular ontology approach manageable. Each ontology has a clear scope, a clear authority for what gets added to it, and a clear interface to the others.

### J.9 When a single ontology *is* the right answer

Two situations where a single ontology is the right call:

**1. Highly regulated, standardized domains.** If you’re doing pharmaceutical adverse-event reporting, ICH MedDRA is the single ontology you use. Period. No `myorg:` extensions, no complementary ontologies. Regulatory compliance requires that everyone use the same vocabulary, and the cost of departing is rejection of your filings. News doesn’t have this constraint; pharma does.

**2. Small, tightly-scoped projects with no extension needs.** If you’re building a knowledge graph of, say, your company’s product catalog, with a fixed schema that won’t change, a single hand-rolled ontology is simpler than federating six. The crossover point is roughly when you start needing to express things in different “shapes” (events vs. attributes vs. lineage vs. spatial geometry) — at that point, modularity wins.

Your news/SEM project is firmly in modular-ontology territory: multiple shapes, evolving scope, and a desire to interoperate with public KGs (Wikidata in particular). Single-ontology would be the wrong choice.

### J.10 Bottom line

For your news/SEM/Neo4j pipeline, the answer is **six complementary ontologies, each authoritative for its own role, joined at the seams via Wikidata IRIs, GeoNames URIs, and PROV-O lineage:**

- **SEM** for event structure, attribution, and viewpoints.
- **Wikidata + your `myorg:` namespace** for domain content predicates, with Wikidata winning whenever there’s a canonical match.
- **schema.org + IPTC** for document metadata and topical classification.
- **GeoSPARQL** for spatial structure — geometry attachment, topological relationships, the queryable spatial backbone.
- **GeoNames** (feature codes + gazetteer) for place typing and canonical place IRIs.
- **PROV-O** for lineage.

The six-stage import workflow operationalizes this: acquire sources → normalize and subset → build the alignment file → enrich per-predicate (and per-place) → push to AI Search → load to Neo4j. A separate post-extraction spatial enrichment step lazily attaches GeoSPARQL geometries and GeoNames feature codes to extracted place mentions using deterministic gazetteer lookups (no LLM involvement). Re-running it on ontology refresh is mechanical and atomic.

You’ll know the modular approach is working when (a) your AI Search slice retrieval naturally returns predicates from multiple namespaces for the same chunk, (b) Wikidata QIDs dominate the entity nodes in Neo4j (with `myorg:` only for genuinely-novel entities), (c) Cypher queries can traverse from a fact through its lineage back to the source article without joins or custom logic, (d) place nodes carry both Wikidata QIDs and GeoNames URIs as `owl:sameAs` so either lookup path resolves to the same node, (e) spatial-containment queries in Cypher (`MATCH (e:Event)-[:HAS_PLACE]->(:Place)-[:SF_WITHIN*]->(country:Place {label:"X"})`) work without any per-event country tagging, and (f) you can swap one ontology out (say, replacing IPTC with something newer for media topics) without touching anything else in the pipeline.

### J.11 Sources for this section

- van Hage et al., *Design and use of the Simple Event Model (SEM)*, 2011. Modular event ontology designed to compose with domain vocabularies.
- IPTC, *rNews* and *SNaP Ontologies*, plus *NewsCodes* SKOS thesaurus. Media metadata and topical classification.
- schema.org, *NewsArticle* and related types. The most widely-deployed news vocabulary; aligned with rNews.
- Wikidata property catalog and the Feng et al. pre-filter recipe (Part B.2). Canonical IRIs for domain entities and stable predicates.
- W3C, *PROV-O: The PROV Ontology*. Lineage as the inter-ontology connective tissue.
- OGC, *GeoSPARQL 1.1: A Geographic Query Language for RDF Data* (OGC 22-047r1, 2024). Spatial structure ontology — Feature/Geometry, WKT serialization, sfWithin/sfContains/sfIntersects topological relations.
- GeoNames, *Ontology v3.3* (`gn:` namespace) and the gazetteer dumps (cities5000, admin1CodesASCII, admin2Codes, countryInfo). Place feature-code taxonomy and the canonical place IRI registry interoperable with Wikidata.
- Garijo et al., *Best Practices for Implementing FAIR Vocabularies and Ontologies on the Web*. Modular ontology design pattern, alignment file conventions.
- Neo4j Labs, *neosemantics (n10s) — Importing Ontologies*. The `n10s.onto.import.fetch` and `n10s.nsprefixes.add` operations used in Stage 6.
- Neo4j, *Spatial values and Point indexes*. The Neo4j 5+ point-index pattern used in Stage 6 for sub-100ms geographic queries.

-----

## Part K. Integrating Structured Event Datasets (ACLED, GTD, POLECAT)

This part addresses how to integrate pre-curated structured event datasets — ACLED, the Global Terrorism Database, POLECAT, UCDP-GED — into the pipeline alongside text extraction. The core conceptual move is that these datasets are not extraction sources, they are *triple sources*. The triples have already been extracted (by professional coders working from news articles, often the same articles your pipeline processes); your job is to *ingest, align, and de-duplicate* rather than re-extract.

The deeper point: ACLED in particular plays two distinct roles in a mature pipeline — as a triple source feeding the graph, and as an evaluation reference validating the text extractor. These roles complement rather than compete, but they have to be designed together because they interact in the graph.

### K.1 Why this is different from everything in Parts D–J

Up to this point the pipeline has assumed unstructured text input: news articles → chunks → LLM extraction → triples. Structured datasets break that assumption. ACLED publishes a CSV (or JSON via API) where each row already encodes an event with actors, location, date, type, and source URLs. There’s nothing to extract from text — the extraction was done by ACLED’s coders.

This means three things change:

**No LLM is involved.** No anchor discovery, no slicing, no grounding, no corroboration. The pipeline is pure deterministic transformation: row → triples. Cost drops by 3+ orders of magnitude per event; latency drops to whatever your CSV-parsing throughput is.

**No grounding is needed.** ACLED’s coders already did corroboration (multi-source verification per event). Your Grounder and Corroborator stages are upstream of ingestion in the architectural sense — they apply to text extraction, not to structured ingestion. Triples flowing in from ACLED carry their own confidence signal in the form of source provenance.

**The pipeline becomes parallel rather than sequential.** Two independent ingestion paths feed the same Neo4j graph: text extraction (Notebooks 1–5 from Part G) and structured ingestion (a new Notebook 6). They share infrastructure (Wikidata canonicalization, GeoNames place enrichment, n10s loading) but run on different schedules and against different sources.

```
Text path (existing):
  News article → chunks → extract → ground → corroborate
              → canonicalize → TTL → n10s → Neo4j
                                          │
                                          ▼
                                   Same graph
                                          ▲
                                          │
Structured path (new):
  ACLED API → CSV rows → row-to-triple mapper
            → canonicalize → TTL → n10s → Neo4j
```

The graph doesn’t know which path produced a given triple — except via the PROV-O lineage, which records exactly that.

### K.2 The three patterns ACLED can play

These are not mutually exclusive. A mature pipeline uses all three for different purposes.

**Pattern 1: Parallel triple source.** Treat ACLED as a co-equal source of events flowing into the graph. Each ACLED row produces a SEM-shaped event node with full place/time/actor structure, joined to your existing graph via Wikidata QIDs (for actors) and GeoNames URIs (for places). Cost: low — deterministic mapping, no LLM. Value: 28 years of pre-curated event data populates your graph from day one.

**Pattern 2: Evaluation reference.** Use ACLED’s coding as a validation signal for your text extractor. Join your news articles to ACLED on source URL; for each shared article, compare what your pipeline extracted against what ACLED’s coders extracted; compute agreement metrics. Cost: moderate — requires a comparison harness. Value: thousands of free evaluation points per week, complementing the small hand-curated gold set from Part H.

**Pattern 3: Entity resolution authority.** Use ACLED’s actor identifiers as a canonicalization source for active-conflict-zone actors that don’t have Wikidata coverage. Extends your AI Search Job 4 (entity-aliases) to include ACLED actor records alongside Wikidata items and GeoNames places. Cost: small — alignment work between Wikidata QIDs and ACLED actor IDs. Value: better resolution for militias, rebel factions, and ad-hoc coalitions that Wikidata’s coverage handles unevenly.

For a news pipeline focused on political/conflict events, **Patterns 1 and 3 are the practical defaults**. Pattern 2 is worth adding once the text extractor is mature enough that disagreement-with-ACLED is informative rather than noisy.

### K.3 The honest assessment of ACLED as ground truth

Pattern 2 deserves nuance. ACLED is a *high-quality, biased, finite reference* — better than the alternative (no validation source) but not the same thing as objective truth. Three strengths and three limits worth being explicit about:

**Strengths:**

- *Professional curation with documented methodology.* Coders trained against a ~100-page codebook; consistent inclusion criteria; published operational definitions of event types and actor types.
- *Multi-source verification.* Events are corroborated across at least two independent sources where possible; `source` column lists the URLs.
- *Stable identifiers across revisions.* Each event has a persistent `event_id_cnty`; revisions preserve the ID, so longitudinal evaluation is meaningful.
- *Coverage at scale.* ~800,000 events from 1997 to present, updated weekly.

**Limits:**

- *Coverage bias.* ACLED focuses on political violence, demonstrations, and strategic developments in conflict-prone or politically tense countries. A general news pipeline that also covers business, technology, sports, or domestic non-conflict politics will have low overlap with ACLED.
- *Temporal selection effects.* ACLED’s coverage of any given country improves over time as their source-monitoring expands. Comparing against 2010 ACLED vs. 2024 ACLED is comparing two different references.
- *Categorization disagreement isn’t always pipeline error.* ACLED’s typology has specific operational definitions that may differ from PLOVER, CAMEO, or your `myorg:` event types. Some pipeline-vs-ACLED disagreements are typological, not factual, and both sides may be defensible.

**The right framing**: ACLED complements rather than replaces your hand-curated gold set. The hand-curated set has perfect precision on 120–150 triples; ACLED has reasonable precision on the political-events subset of your corpus. Use both — strict precision baseline + broad coverage check.

### K.4 The row-to-triple mapping

This is the core deliverable for Pattern 1. ACLED’s CSV columns map onto your existing modular ontology vocabulary as follows:

|ACLED column                          |Maps to                                                           |Notes                                                                                                                                             |
|--------------------------------------|------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------|
|`event_id_cnty`                       |The event IRI: `acled:event_{id}`                                 |Becomes the canonical IRI for the event node                                                                                                      |
|`event_date`                          |`sem:hasTime "{date}"^^xsd:date`                                  |Date-precision only; ACLED doesn’t carry hours                                                                                                    |
|`event_type`                          |`sem:eventType :{type}` via mapping                               |Maps to your event-type taxonomy (PLOVER if used)                                                                                                 |
|`sub_event_type`                      |`myorg:eventSubtype`                                              |More specific than `event_type`                                                                                                                   |
|`actor1`, `actor2`                    |Two `sem:hasActor` triples with `sem:roleType` Initiator/Recipient|Dyadic structure; ACLED’s `inter1`/`inter2` codes give actor types                                                                                |
|`assoc_actor_1`, `assoc_actor_2`      |Additional `sem:hasActor` triples                                 |Less central actors associated with the event                                                                                                     |
|`location` + `latitude` + `longitude` |A place node with `sem:hasPlace`, `geo:hasGeometry`, `geo:asWKT`  |Goes through your existing place-enrichment step                                                                                                  |
|`country`, `admin1`, `admin2`         |`geo:sfWithin` chain to the country/admin levels                  |GeoNames hierarchy provides the parent feature URIs                                                                                               |
|`region`                              |Used for filtering during ingestion, not stored as a triple       |ACLED’s regions are 13 broad geographic groupings                                                                                                 |
|`interaction` (or `inter1` + `inter2`)|Combined with `sem:roleType` for actor categorization             |Maps to ACLED’s 8 actor types: State Forces, Rebel Forces, Militia Groups, Communal/Identity Groups, Rioters, Protesters, Civilians, Foreign/Other|
|`fatalities`                          |`myorg:fatalities` literal on the event                           |Use `xsd:integer`; capture ACLED’s “estimated” flag if available                                                                                  |
|`source`                              |`prov:wasDerivedFrom` chain to source articles                    |Multiple URLs; each becomes a `prov:Entity`                                                                                                       |
|`source_scale`                        |`myorg:sourceScale` literal                                       |ACLED records source quality: National, International, etc.                                                                                       |
|`notes`                               |`rdfs:comment` literal on the event                               |The free-text description; useful for human review                                                                                                |
|`timestamp`                           |`prov:generatedAtTime` on the ingest activity                     |When ACLED last revised this row                                                                                                                  |

A worked example (ACLED row → TTL):

```turtle
@prefix sem:   <http://semanticweb.cs.vu.nl/2009/11/sem/> .
@prefix prov:  <http://www.w3.org/ns/prov#> .
@prefix geo:   <http://www.opengis.net/ont/geosparql#> .
@prefix gn:    <http://www.geonames.org/ontology#> .
@prefix wd:    <http://www.wikidata.org/entity/> .
@prefix owl:   <http://www.w3.org/2002/07/owl#> .
@prefix acled: <https://acleddata.com/api/event/> .
@prefix :      <https://myorg.example/> .

# The event node (default graph)
acled:event_ETH59473 a sem:Event ;
    sem:eventType :Battle ;
    :eventSubtype :ArmedClash ;
    sem:hasActor [ sem:roleType :Initiator ; a :actor_EthiopianGov ] ;
    sem:hasActor [ sem:roleType :Recipient ; a :actor_TPLF ] ;
    sem:hasPlace :place_Mekelle ;
    sem:hasTime "2025-11-04"^^xsd:date ;
    :fatalities 12 ;
    :sourceScale :National ;
    rdfs:comment "Government forces clashed with TPLF fighters near Mekelle..."@en .

# Actor canonicalization (joined to Wikidata where possible, ACLED IDs otherwise)
:actor_EthiopianGov a sem:Actor ;
    rdfs:label "Government of Ethiopia"@en ;
    owl:sameAs wd:Q129286 ;
    :acledActorId "Government of Ethiopia (2018-)" .

:actor_TPLF a sem:Actor ;
    rdfs:label "Tigray People's Liberation Front"@en ;
    owl:sameAs wd:Q43482008 ;
    :acledActorId "TPLF: Tigray People's Liberation Front" .

# Place node enriched via the existing post-extraction enrichment workflow
:place_Mekelle a sem:Place, geo:Feature, gn:P.PPLA ;
    rdfs:label "Mekelle"@en ;
    owl:sameAs wd:Q189831 ;
    owl:sameAs <https://sws.geonames.org/444179/> ;
    geo:hasGeometry [ a geo:Geometry ;
        geo:asWKT "POINT(39.4754 13.4967)"^^geo:wktLiteral ] ;
    geo:sfWithin :place_TigrayRegion .

# PROV-O lineage (urn:graph:source named graph)
acled:event_ETH59473 prov:wasGeneratedBy :acled_ingest_act_42 ;
    prov:wasDerivedFrom acled:source_ETH59473_a, acled:source_ETH59473_b .

:acled_ingest_act_42 a prov:Activity ;
    prov:used acled:row_ETH59473 ;
    prov:wasAssociatedWith :acled_v2026_05 ;
    prov:generatedAtTime "2026-05-04T03:14:22Z"^^xsd:dateTime .

acled:row_ETH59473 a prov:Entity ;
    :acledEventId "ETH59473" ;
    :acledRowHash "sha256:abc..." ;
    :acledRevisionDate "2026-05-04"^^xsd:date .

acled:source_ETH59473_a a prov:Entity ;
    :sourceUrl "https://reuters.com/world/africa/..." ;
    :sourceScale :International .
acled:source_ETH59473_b a prov:Entity ;
    :sourceUrl "https://addisstandard.com/..." ;
    :sourceScale :National .
```

Two things to notice:

**The vocabulary is identical to your text-extraction output.** Same SEM, same GeoSPARQL, same Wikidata IRIs, same PROV-O. A Cypher query that traverses `(:Event)-[:HAS_ACTOR]->(:Actor)` returns both ACLED-ingested events and text-extracted events without distinction; if it wants to filter by source, it traverses to the PROV-O subgraph.

**The `prov:wasAssociatedWith` agent is what marks ACLED-origin triples.** `:acled_v2026_05` is the agent identity for ACLED ingestion at that version; future revisions of ACLED data produce different agent IRIs. This is the same pattern as marking GPT-4-extracted triples vs. GPT-5-extracted triples — agent identity captures which “extractor” produced which triples, regardless of whether the extractor is an LLM or ACLED’s coding team.

### K.5 The deduplication problem

This is the operational headache of Pattern 1, and it can’t be skipped because it’s what determines whether your evaluation queries (Pattern 2) work correctly.

**The setup:** Your text-extraction pipeline processes a Reuters article on the Mekelle clash and produces an event node. Your structured ingestion pipeline pulls ACLED’s coding of the same clash and produces another event node. Now your graph has two nodes representing the same real-world event, with overlapping but not identical attributes (different actor labeling, possibly different fatality counts, slightly different event-type categorization).

**The wrong fix:** hard-merge the two nodes into one. This loses the independent provenance — you can no longer say “this is what ACLED’s coders concluded vs. what our text extractor concluded.” The whole point of Pattern 2 evaluation depends on keeping them distinct.

**The right fix:** link them with `owl:sameAs` (a *suggestion* of identity, not a *commitment* to identity), and let downstream queries decide whether to treat the link as a hard equivalence or a probable-match for analysis purposes.

The mechanism:

```
For each newly-ingested ACLED event:
  Search the existing graph for candidate matching events using:
    - Date within ±1 day
    - Country match
    - Event type compatible (via the ACLED-PLOVER-myorg mapping table)
    - At least one actor in common (after Wikidata canonicalization)
    - Place within 50km (via the GeoSPARQL geometry index)
  
  For each candidate match:
    Compute a similarity score from the above signals
    If score >= 0.75:
      Add owl:sameAs link with myorg:matchConfidence
      Add prov:Activity recording the match decision
    If score >= 0.5 and < 0.75:
      Add myorg:probableSameAs link (weaker than owl:sameAs)
      Queue for human review
    Otherwise:
      Treat as a separate event
```

The same logic runs in reverse when text extraction produces a new event — the matching step looks for existing ACLED events that might be the same event.

**Why `owl:sameAs` and not node merging:** because the two events have legitimately different provenance and may have legitimately different attribute values. ACLED’s coding records 12 fatalities; your text extraction from one article might record “dozens” because that’s what the article said. Both are correct extractions from their respective sources; merging them would force a choice that the data doesn’t support.

**Cypher queries that aggregate across the link:** the standard pattern is to traverse `owl:sameAs` (which n10s materializes as a Neo4j relationship typed `:SAME_AS`) when computing aggregate facts:

```cypher
// Get the consensus fatality count for an event, traversing sameAs links
MATCH (e1:Event {uri: 'acled:event_ETH59473'})
OPTIONAL MATCH (e1)-[:SAME_AS*0..2]-(e2:Event)
RETURN e1.uri AS canonical,
       collect({source: e2.source, fatalities: e2.fatalities}) AS allReadings
```

The `*0..2` traversal handles both the direct `e1 sameAs e2` case and chains where multiple text extractions and ACLED both describe the same event.

### K.6 Pattern 2: The evaluation harness

Once Pattern 1 is in place, Pattern 2 becomes a join over the graph rather than a separate evaluation pipeline.

**The mechanism:**

```cypher
// Find articles that both ACLED and text extraction processed
MATCH (article:Document)
MATCH (acledEvent:Event)-[:WAS_DERIVED_FROM*]->(article)
WHERE acledEvent.namespace = 'acled'
MATCH (textEvent:Event)-[:WAS_DERIVED_FROM*]->(article)
WHERE textEvent.namespace = 'myorg'
RETURN article, acledEvent, textEvent
```

For each (acledEvent, textEvent) pair from the same source article, compute agreement metrics:

|Metric                           |What it measures                                                                                                                                |
|---------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------|
|**Event recall against ACLED**   |Fraction of ACLED-coded events from this article that the text extractor also identified                                                        |
|**Event precision against ACLED**|Fraction of text-extracted events from this article that ACLED also coded (treated cautiously — text might find legitimate events ACLED skipped)|
|**Actor overlap**                |Jaccard similarity of actor sets after Wikidata canonicalization                                                                                |
|**Type compatibility**           |Are the event types compatible under your ACLED↔PLOVER↔myorg mapping table?                                                                     |
|**Place agreement**              |Distance between the two event location geometries; <1km is strong agreement, <50km is weak agreement                                           |
|**Fatality agreement**           |Within ±20% is reasonable for “dozens” vs. “12” cases; outside that range warrants inspection                                                   |

These metrics fold into your existing eval harness from `inversion_diagnostics.py` as a new metric class. Headline numbers go to Application Insights; per-article details go to the audit dashboard.

**The interpretation discipline:** disagreement isn’t automatic pipeline error. ACLED disagreed with the BBC on Tigray casualty counts more than once. The eval harness should report disagreements, not penalize them. Promote a baseline only when the *direction* of disagreement is informative — your pipeline systematically over-counts fatalities, your pipeline misses certain event types, your pipeline gets actor labeling consistently wrong. These are the patterns that justify pipeline changes.

### K.7 Pattern 3: ACLED actor IRIs as a canonicalization authority

This is the smallest of the three integrations. ACLED maintains roughly 50,000 actor records — state forces, rebel groups, militias, parties — many with stable identifiers and detailed activity histories.

The integration extends your AI Search Job 4 (entity-aliases) index from Part I:

```
entity-aliases index (extended)
├─ id                     : key (Wikidata QID, GeoNames URI, or ACLED actor ID)
├─ canonical_label        : searchable, retrievable
├─ aliases                : Collection(String), searchable
├─ aliases_vector         : Collection(Single), HNSW
├─ entity_type            : filterable (Person | Organization | Place | Actor)
├─ namespace              : filterable (wd | gn | acled)
├─ description            : searchable, retrievable
├─ disambiguating_context : retrievable
├─ acled_actor_type       : filterable (StateForces | RebelForces | etc.)
├─ acled_country          : filterable
├─ active_period_start    : filterable, sortable
├─ active_period_end      : filterable, sortable
└─ wikidata_qid           : retrievable (where alignment exists)
```

The new fields (`acled_actor_type`, `acled_country`, `active_period_start`, `active_period_end`, `wikidata_qid`) appear only on ACLED-namespaced records but are queryable as filters when you specifically want to canonicalize against ACLED actors.

Population: pull the ACLED actor list (~50k records) once, refresh quarterly, push to AI Search via Stage 5 of the Part J import workflow. The ACLED actors fit alongside the Wikidata entity items and GeoNames place records in the same index, distinguished by `namespace`.

When the text extractor produces an actor mention like “the SPLA” or “Houthi rebels,” the canonicalization step queries the index. If the best match is an ACLED actor with high confidence and the actor isn’t in Wikidata (or Wikidata’s coverage is thin), the triple gets written with the ACLED IRI plus an `owl:sameAs` to whatever Wikidata QID does exist. This is the same pattern as place canonicalization with GeoNames URIs.

### K.8 The new Notebook 6 in the Part G architecture

Adding structured ingestion means adding a notebook to the five-notebook structure from Part G.3:

**Notebook 6: `06_structured_ingestion.ipynb`**

What it does: pulls ACLED (and optionally GTD, POLECAT, UCDP-GED) via API, applies the row-to-triple mapper from K.4, runs the place-enrichment step from Part J’s post-extraction workflow, runs the deduplication step from K.5, writes TTL to ADLS, and loads to Neo4j via n10s.

Cadence:

- ACLED weekly (matches their update schedule)
- GTD annually (their typical release cadence; supplemented by START’s interim updates if available)
- POLECAT monthly
- UCDP-GED annually

Schedule: kicked off by a separate timer-triggered Azure Function from the nightly text extraction. ACLED’s weekly job runs Friday evenings; the others run on their respective cadences. All feed the same Neo4j graph.

The structured ingestion path is **independent of the text extraction path** — they don’t block each other, don’t share LLM quotas, and fail independently. If text extraction is broken on a given night, structured ingestion still runs; if ACLED’s API is down, text extraction is unaffected.

### K.9 What this changes about your modular ontology stack and import workflow

Three small additions to the architecture in Part J:

**A new `prov:Agent` per structured source.** `:acled_v2026_05`, `:gtd_v2025`, `:polecat_v2026_05`, `:ucdp_ged_v2025` become first-class agents in your PROV-O lineage. Each carries the version of the source dataset and the date it was ingested. When ACLED revises an event’s coding, the new revision flows through with a different agent IRI; the old triples remain queryable but are superseded.

**Event-type alignment additions to the alignment file.** ACLED’s typology (6 event types, 25 sub-event types) maps to PLOVER’s typology (16 categories with modes/contexts) and to your `myorg:` event types. The alignment file from Part J grows by 60–80 mapping triples to bridge them. Auto-generation is partly possible (ACLED publishes its codebook with PLOVER-style hints) but expert review is needed for ambiguous cases (e.g., ACLED’s “Strategic developments / Arrests” doesn’t have a clean PLOVER analog).

**Structured-source rows in the ontology import workflow’s Stage 1.** ACLED actor lists, GTD perpetrator lists, and similar reference data become inputs to Stage 1 alongside the GeoNames gazetteer subset. They’re not ontologies (no OWL classes), they’re *instance data* for the entity-aliases index — same role as the GeoNames gazetteer plays for places. The Stage 4c enrichment step expands to handle them.

Otherwise the architecture is unchanged. Same modular roles, same AI Search index structure, same n10s loading. Structured datasets are *data flowing into the existing architecture*, not new architecture.

### K.10 What this changes about your gold set and eval

Two updates to keep the validation story coherent:

**Gold set construction (Part H) gains an ACLED cross-check step.** When hand-annotating events from news chunks, your annotators check whether ACLED has coded the same event (joining on source URL). If yes, the annotator’s coding can be benchmarked against ACLED’s coding *before* it goes into the gold set. Disagreements get adjudicated in the questions log. This catches cases where the annotator and ACLED genuinely disagree about how to code an event — better to surface that at gold-set construction time than to discover it later via Pattern 2 evaluation.

**The eval harness from `inversion_diagnostics.py` gains a new metric class — agreement against ACLED.** Computed only on the subset of events where both your pipeline and ACLED have processed the same source article. Headlines:

- Event recall against ACLED (per chunk)
- Actor overlap (Jaccard on canonicalized IRIs)
- Place agreement (distance threshold)
- Type compatibility (via mapping table)

These are *complementary* to the gold-set metrics, not replacement. The gold set tests precision against a known-correct reference at small scale; ACLED tests broad consistency with a professional coding standard at large scale. Both signal pipeline health; neither alone is sufficient.

### K.11 The pragmatic recommendation

For your news/SEM/Neo4j/political-events pilot, the staged adoption:

**Stage 1 (immediate, ~1–2 days of work):** Pattern 1, ingestion only. Build the row-to-triple mapper. Run an initial bulk ingest of ACLED’s full archive (~28 years, ~800k events) into Neo4j. This populates the graph with substantive content from day one and lets you exercise the downstream Cypher queries, Power BI dashboards, and any application-layer code against real data. You’re getting a working KG fast.

**Stage 2 (once text extraction is producing output, ~2–3 days of work):** Pattern 2, evaluation harness. Build the comparison code as an extension to Notebook 4. Compute agreement metrics weekly. This is when ACLED starts paying back as a quality signal, complementing the hand-curated gold set.

**Stage 3 (when actor canonicalization becomes a bottleneck, ~1–2 days of work):** Pattern 3, actor authority. Add ACLED actor records to the entity-aliases index. This matters mostly for active-conflict-zone coverage where Wikidata is gappy.

**Don’t treat ACLED as ground truth in the strict sense.** Treat it as a *high-quality independent reference*. Hand-curated gold set → strict precision baseline. ACLED → broad coverage check. Both have a role; neither replaces the other.

**Plan for the deduplication design from day one.** The `owl:sameAs` linking pattern is the right answer; designing it in is much cheaper than retrofitting once the graph has accumulated thousands of duplicate-but-not-merged events.

### K.12 Sources for this section

- ACLED, *ACLED Codebook* and *ACLED API Guide*. The data dictionary for ACLED’s CSV columns, event types, actor types, and interaction codes — the operational source for the K.4 mapping table.
- START (University of Maryland), *Global Terrorism Database*. ~200,000 incidents; similar structure to ACLED but with terrorism-specific attributes (target type, weapon type, claim of responsibility).
- Halterman, Bagozzi, Beger, Schrodt, Scarborough, *PLOVER and POLECAT*, 2023. The structured event dataset built on PLOVER (Part B’s referenced typology); same integration pattern as ACLED, different data cadence.
- Sundberg & Melander, *UCDP-GED* (Uppsala Conflict Data Programme, Georeferenced Event Dataset). Annual release; conflict deaths focus; PRIO Grid co-located.
- W3C, *PROV-O — Agent and wasAssociatedWith*. The mechanism this part uses to mark which triples come from which structured source.
- Neo4j Labs, *neosemantics (n10s) — RDF Import*. The same `n10s.rdf.import.fetch` pattern used for text-extracted TTL works unchanged for structured-ingested TTL.
