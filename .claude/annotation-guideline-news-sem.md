# Annotation Guidelines: News Event Triplet Extraction

**Version:** 0.1 (draft — to be hardened through Phase 3 pilot iterations)
**Domain:** News, media, public communications
**Primary ontology:** Simple Event Model (SEM, van Hage et al.) + IPTC vocabularies + Wikidata for entities
**Annotator:** [your name]
**Last updated:** [date]

-----

## 0. How to use this document

This is a working template, not a finished spec. The expected lifecycle:

1. **Read it through once.** Mark anything that’s wrong, missing, or unclear for your domain — every news outlet has its own conventions.
1. **Fill in the bracketed `[...]` sections** with examples from your actual corpus. The examples are what make the rules operational; abstract rules without examples are why annotation is hard.
1. **Run the Phase 3 pilot** (5 chunks × 2 passes) and use the disagreements to update specific sections. Every rule update gets a date and a one-line rationale at the bottom of the relevant section. Never silently rewrite a rule mid-annotation.
1. **Freeze the version when you start Phase 4.** Bump to `v1.0`, commit to source control. After Phase 4, freeze as `v1.1`. Never edit a frozen version; create a new one.

The rest of this document is organized as the operational rules an annotator follows during Phase 4.

-----

## 1. Scope and out-of-scope

### 1.1 What you’re annotating

You are annotating **events and the entities that participate in them** as they appear in news articles. The unit of annotation is a chunk (typically 2–5 sentences). For each chunk, you produce:

- Anchors (typed character spans for entities, relations, and attribute values)
- Triples (`subject`, `predicate`, `object`) with optional qualifiers, each linked back to anchors
- Negative-space entries (explicit non-triples — claims the chunk does not support)
- A questions log (chunks that made you stop and think)

### 1.2 Source-of-truth principle

> **Annotate what’s stated in the chunk, not what you know to be true.**

If the chunk says *“Acme will announce results next week,”* that supports `(Acme, plans, results_announcement)` with a `point_in_time` of “next week.” It does **not** support `(Acme, has_quarterly_revenue, $X)` even if you happen to know last quarter’s number from elsewhere. This is the single most common failure mode in news annotation: enriching the gold from your own knowledge.

### 1.3 In-scope event types (SEM `eventType`)

The starting set, drawn from common news event categories. Trim to what your corpus actually contains.

|Event type                   |When to use                              |Example chunk text                   |
|-----------------------------|-----------------------------------------|-------------------------------------|
|`Acquisition` / `Merger`     |Corporate M&A, asset purchase            |“Acme acquired Initech for $2B”      |
|`Appointment` / `Departure`  |Hiring, firing, resignation, succession  |“Smith was named CFO”                |
|`Announcement`               |Company or government statements         |“The Fed announced a rate hike”      |
|`Litigation` / `Settlement`  |Lawsuits, judgments, regulatory actions  |“The DOJ filed suit against Initech” |
|`ProductLaunch`              |New product, service, or initiative      |“Acme launched the X1 product line”  |
|`FinancialEvent`             |Earnings, IPOs, funding rounds, dividends|“Acme reported Q3 revenue of $2.1B”  |
|`Election` / `PoliticalEvent`|Vote results, appointments, legislation  |“The Senate confirmed Doe by 51-49”  |
|`Disaster` / `Incident`      |Accidents, natural events, attacks       |“A 6.2 quake struck the region”      |
|`Agreement` / `Partnership`  |Deals, contracts, alliances, treaties    |“The two firms signed a 10-year deal”|
|`Statement`                  |Quoted speech, official position         |“The CEO said Q4 would be strong”    |
|`Meeting` / `Conference`     |Summits, talks, events                   |“Leaders met in Geneva”              |

[Mark which of these apply to your corpus. Add domain-specific event types and remove those that don’t appear. Aim for 5–10 final event types.]

### 1.4 Out-of-scope (annotate as `negative_space` if mentioned)

- **Background context not framed as an event.** “Acme, a Boston-based software company, …” supports `(Acme, headquartered_in, Boston)` only if your scope rules in (see Predicate List below). Background facts are tempting; if you include them, your gold conflates extraction quality with general fact-mining.
- **Author opinion and analysis.** “This is a bold move by Acme” — not a triple.
- **Reader-directed content.** “Read more here,” “Subscribe for…”
- **Promotional content embedded in articles.** Native advertising, sponsor mentions outside actual news content.
- **Aggregated industry-level claims.** “The semiconductor industry grew 12% last year” — not tied to a specific actor in a specific event. Out of scope unless you specifically need industry-level triples (decide once, document here).
- **Hypotheticals, counterfactuals.** “If rates rise, Acme could face pressure” — out of scope.
- **Direct quotes about feelings or beliefs.** “Smith said he was confident” — not an event with a verifiable subject/object.

[Add domain-specific exclusions here as you discover them in Phase 3.]

### 1.5 Granularity rule

**Sentence-level triples only** for v1.0. Cross-sentence coreference resolution is a separate annotation task and conflates extraction quality with coreference quality. If a pronoun in sentence 2 refers to an entity introduced in sentence 1, annotate the triple **only if the chunk text makes the link explicit by surface form** (apposition, repeated name, possessive). Skip it if it relies on world-knowledge resolution.

[Revisit this after Phase 3. If your corpus has heavy pronoun-resolution patterns, you may need to relax this.]

-----

## 2. Entity types (SEM `Actor`, `Place`, `Time`, plus subtypes)

### 2.1 Core types

These map to SEM’s core classes. Use the most specific subtype; fall back to the parent if uncertain.

|Type               |SEM mapping          |Definition                          |Examples                                             |
|-------------------|---------------------|------------------------------------|-----------------------------------------------------|
|`Person`           |`sem:Actor`          |A named individual human            |“Tim Cook,” “President Smith,” “Ms. Chen”            |
|`Organization`     |`sem:Actor`          |Company, agency, NGO, party         |“Acme Corp,” “the FDA,” “the Democratic Party”       |
|`GovernmentBody`   |`sem:Actor` (subtype)|Specific government entity          |“the US Senate,” “the DOJ,” “the European Commission”|
|`MediaOrganization`|`sem:Actor` (subtype)|News outlets when they are the actor|“Reuters reported,” “the Wall Street Journal said”   |
|`Location`         |`sem:Place`          |Geographic place                    |“Boston,” “the Indo-Pacific region,” “Heathrow”      |
|`Facility`         |`sem:Place` (subtype)|Specific structures                 |“Acme’s Austin plant,” “JFK airport”                 |
|`Date` / `Time`    |`sem:Time`           |Temporal reference                  |“2019,” “Q3 2024,” “Tuesday morning”                 |
|`MonetaryAmount`   |(literal)            |Currency value                      |“$2 billion,” “€500m,” “ten million yen”             |
|`Quantity`         |(literal)            |Numeric measurement with unit       |“12%,” “200 employees,” “5,000 units”                |
|`Product`          |(custom)             |Named product or service            |“the iPhone 15,” “ChatGPT,” “the X1 line”            |
|`Role` / `Position`|`sem:Role`           |Title or position                   |“CEO,” “Senator,” “Head of Research”                 |
|`Event`            |`sem:Event`          |Named or dateable occurrence        |“the 2024 election,” “Hurricane Maria”               |
|`LegalAction`      |`sem:Event` (subtype)|Specific suit, case, ruling         |“United States v. Acme,” “the antitrust ruling”      |

### 2.2 Type assignment rules

- **Most specific wins.** If a person is named with their organizational role, the entity is `Person`; the role gets its own `Role` anchor.
- **Coreference and aliases.** If “Tim Cook,” “Cook,” and “Apple’s CEO” all appear in the same chunk and refer to the same individual, create *separate anchors* (each with its own char span) but link them in the IRI: all three anchors reference `wd:Q265852` (Tim Cook’s Wikidata ID). The pipeline will be tested on this — don’t merge the anchors.
- **Generic vs. specific.** “the company” alone is too generic to anchor. “the company” *immediately following* “Acme Corp” can be anchored to Acme via apposition. Document the specific apposition rules in section 4.
- **Don’t anchor pronouns.** “He said” — the “he” gets no anchor. The triple is anchored to whichever named reference establishes the antecedent within the chunk.

[Add domain-specific type rules. News corpora often need specific guidance on titles like “the President” — does it always resolve to the current officeholder? Document the call.]

-----

## 3. Predicate list

This is the predicate set you start with. **Do not invent new predicates during annotation.** If a chunk supports something not in this list, log it in the questions log and either skip the triple or add the predicate to the next version of the guidelines (with a Phase 5 review).

### 3.1 SEM core predicates (always available)

These are the primary connectives between events and their participants:

- **`sem:hasActor`** — links an event to a participant. Use when an entity does or experiences the event.
- **`sem:hasPlace`** — links an event to its location.
- **`sem:hasTime`** — links an event to a time instance or interval.
- **`sem:hasSubEvent`** / **`sem:subEventOf`** — for hierarchical events.
- **`sem:eventType`** — assigns an event type from section 1.3.
- **`sem:roleType`** — qualifies *how* an actor participated. Use a `Role` anchor as the value.
- **`sem:accordingTo`** — attribution. The source making the claim. Critical in news; see section 5.

### 3.2 Domain predicates (extend SEM)

For your `myorg:` namespace, predicates expressing the actual news content. The starter set:

#### Corporate / financial

- `myorg:acquired` — `(Acquirer, acquired, Acquiree)`. Domain `Organization`, range `Organization`.
- `myorg:acquiredBy` — inverse of `acquired`.
- `myorg:headquarteredIn` — `(Organization, headquarteredIn, Location)`. Use only if the chunk frames the location as a fact about the organization, not as background.
- `myorg:hasRevenue` — `(Organization, hasRevenue, MonetaryAmount)`. Always pair with a `point_in_time` qualifier.
- `myorg:hasCEO` / `hasCFO` / `hasChair` — leadership roles. Prefer `myorg:positionHeld` (below) for most cases; use these only when the chunk specifically asserts the role as ongoing.
- `myorg:announced` — `(Actor, announced, Statement_or_Event)`.
- `myorg:reportedFinancialResults` — for earnings statements specifically.
- `myorg:partneredWith` — symmetric. `(Org_A, partneredWith, Org_B)` and inverse both annotated.
- `myorg:investedIn` — `(Investor, investedIn, Investee)`. Pair with `monetary_amount` qualifier.

#### Person / role

- `wdt:P39` (`positionHeld`) — `(Person, positionHeld, Role)` with `employer` and time qualifiers.
- `myorg:appointedTo` — for the act of appointment as an event.
- `myorg:steppedDownFrom` — for resignations/departures.
- `myorg:succeeded` — `(Successor, succeeded, Predecessor)`.

#### Statement / attribution

- `myorg:said` — `(Actor, said, Quote_or_Claim)`. The `Quote_or_Claim` is the object string; the predicate captures the speech act.
- `myorg:reportedBy` — `(Event_or_Claim, reportedBy, MediaOrganization)`. For attributing claims to news outlets.
- `myorg:confirmed` / `myorg:denied` — for confirmed/denied claims.

#### Government / legal

- `myorg:filed` — `(Plaintiff, filed, LegalAction)`.
- `myorg:ruled` — `(Court, ruled, Outcome)`.
- `myorg:passed` — `(LegislativeBody, passed, Legislation)`.
- `myorg:signed` — `(Signatory, signed, Agreement_or_Document)`.
- `myorg:investigated` — `(Investigator, investigated, Subject)`.

[Add domain predicates here as you discover them. Keep the list tight — TrustGraph’s recommendation is 50–200 predicates total. For the gold-set pilot, target 25–40 predicates.]

### 3.3 Predicate selection rule

When a chunk supports a triple and *multiple predicates could apply*, pick using this priority order:

1. **The most specific predicate available** in the list. `myorg:acquired` over `myorg:partneredWith`.
1. **The predicate whose definition matches the chunk’s framing**, not the broader category. If the chunk says “Acme bought a stake in Initech,” that’s `myorg:investedIn`, not `myorg:acquired`, even if the stake is large.
1. **SEM core over domain predicate** when both apply at the same specificity. Prefer `sem:hasActor` with `roleType` over a custom role-specific predicate.
1. **When in doubt, skip and log.** A skipped-and-logged triple is a guideline improvement; a guessed triple is silent gold contamination.

-----

## 4. The hard cases (write your rules here)

These are the chunks you will encounter repeatedly, and the rules need to be operational *before* you hit them in Phase 4.

### 4.1 Hedged and uncertain claims

Examples:

> “Acme **may** announce results next week.”
> “Sources **suggest** Initech is exploring a sale.”
> “The deal is **expected to close** by Q4.”

**Rule (default):** Annotate as triples *with* an explicit `myorg:hedged` qualifier set to `true`. The pipeline should be measurable on whether it correctly captures the hedge.

**Alternative rule:** Skip hedged claims entirely. Use this if your downstream use case can’t tolerate hedge metadata.

[Pick one. Document the choice. Phase 3 will expose whether the call was right.]

### 4.2 Negation

Examples:

> “Acme is **not** in talks with Initech.”
> “The CEO **denied** the rumors.”

**Rule:** Annotate the triple with a `myorg:negated` qualifier set to `true`. The `myorg:denied` predicate is the *speech act* (someone denied something); the underlying triple about the denied content gets `negated: true`.

So *“The CEO denied the merger rumors”* yields **two** triples:

- `(theCEO, myorg:denied, mergerRumors)` — speech act, no negation qualifier
- `(Acme, myorg:merging_with, Initech)` with `negated: true, accordingTo: theCEO` — the underlying claim

[Confirm this matches your use case. Some applications only need the speech act; others need the underlying claim.]

### 4.3 Attribution and viewpoints (SEM `accordingTo`)

This is where SEM earns its keep over simpler ontologies. News articles routinely report claims from multiple viewpoints, and conflating “what happened” with “who said it happened” is a common bug.

Example:

> “Acme said Q4 revenue would top $2B; analysts at GSI estimated $1.8B.”

Two triples, each with explicit `sem:accordingTo`:

- `(Q4_revenue_event, hasValue, $2B)` with `accordingTo: Acme`
- `(Q4_revenue_event, hasValue, $1.8B)` with `accordingTo: GSI_analysts`

**Rule:** **Every claim that is attributed to a source in the text gets a `sem:accordingTo` qualifier**, even if the source is the article itself. If no source is given, mark `accordingTo: article` (with the article’s IRI). Do not infer attribution.

This is the single most important convention for news annotation. SEM’s view system is designed for it.

### 4.4 Dates and time intervals

News dates have a few specific conventions:

- **Relative dates** (“Tuesday,” “next week,” “yesterday”) — annotate as written. Do *not* resolve to a specific date based on the article’s publication date. If you do resolve, the eval can’t measure whether the pipeline correctly handles relative-date resolution. If your downstream needs resolved dates, do it in a separate post-processing step against gold.
- **Date ranges** (“between January and March”) — use SEM’s `hasEarliestBeginTimeStamp` and `hasLatestEndTimeStamp`.
- **Approximate dates** (“around 2019,” “in the early 2000s”) — annotate the surface form. Mark with a `myorg:approximate` qualifier.
- **Implicit dates** — if the article was published 2024-03-15 and says “yesterday,” do not silently fill in 2024-03-14. Either skip the triple or annotate with the surface form “yesterday” and a `myorg:resolveAgainstPubDate: true` qualifier.

### 4.5 Lists and conjunctions

Example:

> “Acme acquired Initech, Globex, and Hooli in 2019.”

**Rule:** Three separate triples, each with the same `point_in_time` qualifier, each with its own anchor for the object. Do not merge into one triple with a list-valued object.

Example:

> “Smith and Chen co-founded Acme in 2010.”

**Rule:** Two separate triples (Smith and Chen each as subject of `myorg:cofounded`). The `Acme` anchor is shared by both triples.

### 4.6 Possessives and apposition

Example:

> “Acme’s CFO Sarah Chen led the deal.”

**Rule:** Two triples:

- `(Sarah_Chen, sem:roleType, CFO)` with `employer: Acme`
- `(Sarah_Chen, myorg:led, theDeal)`

The possessive “Acme’s CFO” is treated as licensing the apposition. Without “Acme’s,” “CFO Sarah Chen” alone would still license `(Sarah_Chen, sem:roleType, CFO)` but without an `employer`.

### 4.7 Quotes

Direct quotes are a special case in news annotation.

> John Smith said, “We expect Q4 to be strong.”

**Rule:** Annotate the speech act as:

- `(JohnSmith, myorg:said, theQuoteContent)`

If the quote *itself* contains an extractable claim (“We expect Q4 to be strong”), annotate that claim as an additional triple **with `accordingTo: JohnSmith`**:

- `(theCompany, myorg:expects, strongQ4)` with `accordingTo: JohnSmith`

The “theCompany” subject may or may not be resolvable to a specific organization — depends on whether the chunk gives enough context. If “we” is genuinely ambiguous, skip the inner triple; the speech-act triple stands alone.

### 4.8 Events vs. event-types

> “The Senate confirmed Doe.”

This describes an event. SEM models it as:

- An `Event` instance: `event_001`
- `(event_001, sem:eventType, ConfirmationVote)` (the type assignment)
- `(event_001, sem:hasActor, USsenate)` with `roleType: Confirmer`
- `(event_001, sem:hasActor, JaneDoe)` with `roleType: Confirmee`
- `(event_001, sem:hasTime, theDateOfTheVote)` if stated

**Rule:** For each event mention, annotate as an Event with its event-type, then attach actors with role types, place, and time. Don’t flatten “Senate confirmed Doe” into a single `(Senate, confirmed, Doe)` triple — you lose the event identity, the time, the place, and the role structure that makes downstream queries possible.

This is the bit of SEM that takes the most getting used to. The reward is that all the metadata about the event (time, place, attribution, conflicting accounts) hangs off one event node.

### 4.9 Implicit roles

> “The CEO resigned amid the scandal.”

The CEO has a role at an implicit organization. If the chunk does not name the organization (it might be obvious from earlier context), **do not** infer it. Annotate `(theCEO, sem:roleType, CEO)` with no `employer`. Log a question if this happens repeatedly — it may indicate your chunks are too small.

### 4.10 Symmetric and inverse predicates

When you have both directions in your predicate list (`acquired` / `acquiredBy`), pick the direction that matches the **grammatical subject** of the sentence.

- “Acme acquired Initech” → `(Acme, acquired, Initech)` only.
- “Initech was acquired by Acme” → `(Initech, acquiredBy, Acme)` only.

**Rule:** Do *not* annotate both directions. The pipeline’s job, post-extraction, is to materialize inverse triples via OWL `inverseOf`. The gold set should reflect what’s in the surface text.

For symmetric predicates (`partneredWith`), annotate both directions only if both surface forms appear. *“Acme and Initech announced a partnership”* gives you `(Acme, partneredWith, Initech)` *and* `(Initech, partneredWith, Acme)` because the surface form is symmetric. *“Acme partnered with Initech”* gives only the first direction.

-----

## 5. Confidence tiers and qualifier conventions

### 5.1 Annotation confidence levels

For your `confidence` field on each triple:

- **`high`** — the triple is unambiguously stated in the chunk; you’d defend it against a reviewer without hesitation.
- **`medium`** — the triple is stated, but with hedging, indirect phrasing, or moderate apposition resolution. You think it’s right but a careful reviewer might disagree.
- **`low`** — the triple stretches the surface text. You’re including it because the rule says to, but you’d lose a coin flip on whether someone else would annotate it.

The eval harness should compute strict-baseline metrics on `high`-only triples and lenient-baseline metrics on the full set. Aim for ~70% `high`, ~25% `medium`, ~5% `low` in your final gold set. If `low` exceeds 10%, your scope is too aggressive — tighten and re-annotate.

### 5.2 Standard qualifiers

Qualifiers are kev-value attributes on triples that don’t fit the predicate’s signature. Use these consistently:

- `point_in_time` — when the triple’s claim was true, in xsd:date or surface form
- `start_time`, `end_time` — for triples valid over an interval
- `monetary_amount` — when a value is associated (e.g., on `acquired`)
- `employer` — when a `positionHeld` triple needs employer context
- `accordingTo` — see section 4.3, mandatory when source is stated
- `hedged` — boolean, see section 4.1
- `negated` — boolean, see section 4.2
- `approximate` — boolean, for fuzzy dates/quantities
- `confidence_in_text` — high/medium/low — the *article’s* confidence (independent of yours)

Add domain qualifiers only after Phase 3. Ad-hoc qualifiers are gold-set drift.

-----

## 6. Negative space conventions

Every chunk JSON has a `negative_space` field. Populate it with one entry per **predicate that the chunk plausibly *could* have stated but didn’t**.

The purpose: catch hallucinating pipelines. A pipeline that fabricates plausible-but-unstated triples will fail negative-space checks immediately.

### 6.1 What to write

For each chunk, look at the entities you anchored and ask: “What *common* triples involving these entities are *not* supported by the chunk?” Write those as negative-space entries.

Example chunk:

> “Acme Corp acquired Initech in 2019 for $2 billion.”

Negative-space entries:

- “No `(Acme, headquartered_in, X)` — location not stated.”
- “No `(Initech, headquartered_in, X)` — location not stated.”
- “No `(Acme, hasCEO, X)` — leadership not stated.”
- “No `(Acme, hasRevenue, X)` for any year — financial details not stated.”
- “No `(theAcquisition, sem:hasPlace, X)` — deal location not stated.”

These are the “high-prior” triples a model trained on Wikipedia infoboxes might fabricate. Your gold needs to actively reject them.

### 6.2 What not to write

Don’t list every conceivable triple — just the ones a reasonable extractor might fabricate. A chunk about an acquisition doesn’t need negative-space entries for “(Acme, plays_sport, X)” or “(Initech, has_genre, X).” Stay within the predicate types your pipeline could plausibly produce.

### 6.3 Coverage target

Aim for **3–8 negative-space entries per non-empty-content chunk**. The 15% of chunks you sampled as deliberately content-free should have *no* expected triples and a few high-prior negative-space entries reflecting what a hallucinating pipeline might generate from headlines or promotional content.

-----

## 7. The IRI strategy

Every entity and predicate gets an IRI (Internationalized Resource Identifier). The IRIs are how the gold set, the pipeline, and Neo4j-via-n10s align.

### 7.1 Namespace conventions

- **`sem:`** — `http://semanticweb.cs.vu.nl/2009/11/sem/` — SEM core (`sem:hasActor`, `sem:Event`, etc.)
- **`wd:`** — `http://www.wikidata.org/entity/` — for canonical real-world entities (use Wikidata QIDs whenever possible: `wd:Q312` for Apple, `wd:Q265852` for Tim Cook)
- **`wdt:`** — `http://www.wikidata.org/prop/direct/` — for Wikidata-backed predicates (`wdt:P39` for `positionHeld`)
- **`schema:`** — `https://schema.org/` — for `schema:NewsArticle`, `schema:author`, `schema:datePublished` and other publication-metadata predicates
- **`iptc:`** — `http://cv.iptc.org/newscodes/...` — IPTC NewsCodes for media-topic classification
- **`myorg:`** — `https://[your-domain]/ontology/` — your minted predicates and entities not in Wikidata

### 7.2 Entity IRI rules

- **If the entity exists in Wikidata, use the Wikidata QID.** “Apple Inc.” → `wd:Q312`. Look it up before inventing a `myorg:` IRI.
- **If the entity is unique to your corpus**, mint a `myorg:` IRI using a slugified canonical name: `myorg:AcmeCorp`, `myorg:SarahChen_Acme_CFO`.
- **For Events, mint a `myorg:` IRI per event instance.** `myorg:event_acmeAcquiredInitech_2019`. Events are instance-level; don’t try to canonicalize them across chunks unless you’re very sure they’re the same event.
- **For Roles, use `sem:Role` with a type IRI.** Role types come from a controlled vocabulary: `myorg:role/CEO`, `myorg:role/CFO`, `myorg:role/Senator`. Avoid free-text role values.

### 7.3 Predicate IRI rules

- **Use SEM where SEM applies.** `sem:hasActor`, `sem:hasPlace`, `sem:hasTime` are non-negotiable.
- **Use Wikidata predicates when they exist.** `wdt:P39` (`positionHeld`) is universal. Don’t mint `myorg:positionHeld`.
- **Mint `myorg:` predicates only when nothing in SEM, Wikidata, or schema.org fits.** Most news content does need some custom predicates; aim for 25–40 of them total.
- **Do not invent predicates during annotation.** The list is fixed in section 3.

### 7.4 The unresolved-entity rule

You will encounter entities you cannot confidently resolve to a Wikidata QID — small companies, low-profile people, niche organizations. Mint a `myorg:` IRI for them and **add a `myorg:resolutionStatus: "unresolved"` qualifier** on every triple where they appear as subject or object. This lets the eval treat resolution failures separately from extraction failures.

-----

## 8. Worked example (use as your reference)

Source chunk (synthetic):

> Acme Corp announced on Tuesday that it would acquire Initech for $2.4 billion in cash. The deal, expected to close in Q4 2019, will see Initech’s CEO Sarah Chen step down. Reuters reported that the price was 18% above Initech’s market valuation. Acme declined to comment on integration plans.

What the annotated chunk JSON should look like (abbreviated):

```json
{
  "chunk_id": "chunk_017",
  "document_id": "doc_005",
  "chunk_text": "Acme Corp announced on Tuesday that it would acquire Initech for $2.4 billion in cash. The deal, expected to close in Q4 2019, will see Initech's CEO Sarah Chen step down. Reuters reported that the price was 18% above Initech's market valuation. Acme declined to comment on integration plans.",
  "char_offset_in_doc": 412,
  "annotated_at": "2026-05-04",
  "annotator": "primary",
  "stratum": "predicate-rich",
  "anchors": [
    {"id": "a1", "text": "Acme Corp",       "type": "Organization",   "char_start": 0,   "char_end": 9,   "iri": "myorg:AcmeCorp"},
    {"id": "a2", "text": "Tuesday",          "type": "Date",          "char_start": 23,  "char_end": 30,  "iri": "_:tuesday"},
    {"id": "a3", "text": "Initech",          "type": "Organization",   "char_start": 56,  "char_end": 63,  "iri": "myorg:Initech"},
    {"id": "a4", "text": "$2.4 billion",     "type": "MonetaryAmount", "char_start": 68,  "char_end": 80,  "iri": "_:price1"},
    {"id": "a5", "text": "Q4 2019",          "type": "Date",           "char_start": 116, "char_end": 123, "iri": "_:q42019"},
    {"id": "a6", "text": "Sarah Chen",       "type": "Person",         "char_start": 146, "char_end": 156, "iri": "myorg:SarahChen"},
    {"id": "a7", "text": "CEO",              "type": "Role",           "char_start": 142, "char_end": 145, "iri": "myorg:role/CEO"},
    {"id": "a8", "text": "Reuters",          "type": "MediaOrganization","char_start":175,"char_end": 182, "iri": "wd:Q190685"},
    {"id": "a9", "text": "18%",              "type": "Quantity",       "char_start": 209, "char_end": 212, "iri": "_:premium1"}
  ],
  "triples": [
    {
      "id": "t1",
      "subject": {"value": "Acme Corp", "anchor_id": "a1", "iri": "myorg:AcmeCorp"},
      "predicate": {"value": "announced", "iri": "myorg:announced"},
      "object": {"value": "the_acquisition_event", "anchor_id": null, "iri": "myorg:event_acmeAcquireInitech"},
      "qualifiers": {"point_in_time": "Tuesday"},
      "confidence": "high",
      "notes": "Speech-act announcement; the underlying acquisition is t2."
    },
    {
      "id": "t2",
      "subject": {"value": "Acme Corp", "anchor_id": "a1", "iri": "myorg:AcmeCorp"},
      "predicate": {"value": "acquired", "iri": "myorg:acquired"},
      "object": {"value": "Initech", "anchor_id": "a3", "iri": "myorg:Initech"},
      "qualifiers": {
        "monetary_amount": "$2.4 billion",
        "point_in_time": "Q4 2019",
        "hedged": false,
        "approximate": false
      },
      "confidence": "high",
      "notes": "Q4 2019 is the expected close date — annotate as point_in_time but flag in negative-space that this is a future-dated claim."
    },
    {
      "id": "t3",
      "subject": {"value": "Sarah Chen", "anchor_id": "a6", "iri": "myorg:SarahChen"},
      "predicate": {"value": "positionHeld", "iri": "wdt:P39"},
      "object": {"value": "CEO", "anchor_id": "a7", "iri": "myorg:role/CEO"},
      "qualifiers": {"employer": "myorg:Initech"},
      "confidence": "high",
      "notes": "Apposition: 'Initech's CEO Sarah Chen' licenses both role and employer."
    },
    {
      "id": "t4",
      "subject": {"value": "Sarah Chen", "anchor_id": "a6", "iri": "myorg:SarahChen"},
      "predicate": {"value": "steppedDownFrom", "iri": "myorg:steppedDownFrom"},
      "object": {"value": "CEO of Initech", "anchor_id": "a7", "iri": "myorg:role/CEO_Initech"},
      "qualifiers": {"hedged": true, "point_in_time": "Q4 2019"},
      "confidence": "medium",
      "notes": "'Will see ... step down' — future-tense, hedged."
    },
    {
      "id": "t5",
      "subject": {"value": "the_acquisition_price", "anchor_id": "a4", "iri": "_:price1"},
      "predicate": {"value": "premiumOver", "iri": "myorg:premiumOver"},
      "object": {"value": "18%", "anchor_id": "a9", "iri": "_:premium1"},
      "qualifiers": {"accordingTo": "wd:Q190685"},
      "confidence": "high",
      "notes": "Reuters attribution is explicit and required."
    }
  ],
  "negative_space": [
    "No (AcmeCorp, headquarteredIn, X) — location not stated.",
    "No (Initech, headquarteredIn, X) — location not stated.",
    "No (AcmeCorp, hasCEO, X) — Acme's leadership not stated in this chunk.",
    "No (theAcquisition, sem:hasPlace, X) — deal location not stated.",
    "No (Initech, hasRevenue, X) for any year — financial details not stated beyond the deal price.",
    "No triple supporting Acme's response on integration plans — the chunk explicitly states they declined to comment."
  ],
  "questions_log": [
    {
      "question": "Should 'Acme declined to comment' be annotated as (Acme, declinedToCommentOn, integrationPlans)?",
      "decision": "No — declination is a non-statement, not an event. Adding a predicate for it would create a flood of negative speech acts. Skipped.",
      "applied_to_guidelines": true
    }
  ]
}
```

The example is dense on purpose — most of your chunks will be simpler. Use this as the structural template; the simpler chunks just have fewer of each section.

-----

## 9. Daily annotation routine

How to actually run a 2-hour annotation block:

1. **5 min:** re-read sections 1.4 (out of scope), 4 (hard cases), and 6 (negative space) from this document. Yes, every block. Reading them again is the cheapest way to keep guidelines top-of-mind.
1. **15 min × 5–7 chunks:** annotate. For each chunk:
- Read the chunk twice before opening the JSON.
- Anchor every entity, role, date, and amount that’s potentially in scope.
- Write triples. For each triple, ask: is it stated? what’s the predicate? what qualifiers apply?
- Write 3–8 negative-space entries.
- If you stop and think for >30 seconds, add to the questions log and *make a decision* — don’t leave the chunk in an indeterminate state.
1. **5 min:** end-of-block review. Did the questions log generate any rule clarifications? If so, write them to a “guidelines updates pending” file. Apply them at the end of the day.
1. **Take a 30-minute break.** Annotation accuracy degrades after ~90 minutes of continuous work. The PICKLE study found this; treat it as a rule.
1. **End of day:** apply pending guideline updates. Re-read the day’s annotations against the updated rules. Fix inconsistencies *now*, not at Phase 5 — Phase 5 catches structural errors, not interpretation drift.

-----

## 10. Guideline change log

Every rule change goes here, with date and one-line rationale. Phase 3 will produce most of the entries; Phase 4 should produce few; Phase 5 produces zero (changes there mean a v1.1 freeze, not an in-place edit).

|Date  |Section  |Change        |Rationale|
|------|---------|--------------|---------|
|[date]|[section]|[what changed]|[why]    |
|      |         |              |         |

-----

## 11. Sources used to construct this template

- van Hage et al., *Design and use of the Simple Event Model (SEM)*, 2011. Core SEM classes (`Event`, `Actor`, `Place`, `Time`, `Role`) and the `accordingTo` viewpoint mechanism.
- IPTC, *rNews and SNaP* news ontologies; *NewsCodes* SKOS thesaurus. Domain conventions for news content.
- schema.org, *Markup for News* — `NewsArticle` and related types.
- Wikidata property and entity IRI conventions (`wd:`, `wdt:` namespaces).
- Manica et al., *PICKLE: Plant Science Knowledge Graph Corpus*, in silico Plants 2024. Iterative-guideline-refinement methodology, 90-minute attention rule.
- Kilicoglu et al., *Semantic predication gold standard from biomedical literature*. Multi-phase annotation, IAA progression with iterative guidelines.
- D’Souza & Auer, NLPCONTRIBUTIONGRAPH, arXiv:2010.04388. Triple-level annotation difficulty as a baseline expectation.
- Schroeder et al., *Just Put a Human in the Loop?*, arXiv:2507.15821. Why this template instructs you not to look at LLM output during Phase 4.
