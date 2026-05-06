# NL→Cypher Eval Set — v0 (Synthetic Graph)

**Version:** 0.0 — written against the synthetic graph before real BBC Monitoring data is ingested.
**Schema:** SEM + Wikidata-aligned predicates + `myorg:` extensions, ingested via n10s (`handleVocabUris=SHORTEN, handleRDFTypes=LABELS`).
**Coverage:** 25 triples across all six intent classes.
**Owner:** DS team. Freeze at v1.0 when real data lands; do not edit frozen versions.

---

## How to use this file

Each entry has four testable fields:

| Field | What you're testing |
|---|---|
| `expected_cypher` | Structural correctness — does the generated query have the right shape? |
| `expected_params` | Parameter extraction — are literals parameterised, not hardcoded? |
| `expected_node_ids` | Result correctness — does the query return the right entities from the synthetic graph? |
| `expected_row_count` | Sanity — does the cardinality match? Catches cartesian products and missing LIMITs. |

**Scoring — two tiers:**

- **Strict match**: generated Cypher returns exactly `expected_node_ids` when run against the synthetic graph.
- **Lenient match**: generated Cypher returns a superset of `expected_node_ids` with no obviously wrong nodes (i.e., all expected nodes present; extras are acceptable context). Use this for neighborhood and path queries.

**Target before real data:** ≥ 80% strict on count/filter/aggregation; ≥ 80% lenient on path/neighborhood.

**Re-run on real data:** same questions, update `expected_node_ids` and `expected_row_count` from ground truth. If accuracy drops significantly, entity linking is the most likely cause — check resolution of the named entities in each failing question.

---

## Synthetic entity registry

These IDs are used in `expected_node_ids` below. Replace with real element IDs after graph ingestion.

```
syn:P001  — Vladimir Putin         (Person)
syn:P002  — Volodymyr Zelensky     (Person)
syn:P003  — Yevgeny Prigozhin      (Person)
syn:P004  — Emmanuel Macron        (Person)
syn:P005  — António Guterres       (Person)
syn:P006  — Sergei Shoigu          (Person)

syn:O001  — Russian Ministry of Defence    (GovernmentBody)
syn:O002  — Wagner Group                   (Organization)
syn:O003  — NATO                           (Organization)
syn:O004  — United Nations                 (Organization)
syn:O005  — African Union                  (Organization)
syn:O006  — International Monetary Fund    (Organization)
syn:O007  — IRGC                           (Organization)
syn:O008  — Iranian State Broadcasting     (MediaOrganization)
syn:O009  — TASS                           (MediaOrganization)

syn:L001  — Russia          (Location)
syn:L002  — Ukraine         (Location)
syn:L003  — Sudan           (Location)
syn:L004  — Mali            (Location)
syn:L005  — Burkina Faso    (Location)
syn:L006  — Niger           (Location)
syn:L007  — Geneva          (Location)
syn:L008  — Kyiv            (Location)
syn:L009  — Beijing         (Location)
syn:L010  — China           (Location)

syn:E001  — Prigozhin Mutiny (2023)        (Event / MilitaryAction)
syn:E002  — Wagner Mali Deployment         (Event / MilitaryAction)
syn:E003  — Sudan Civil War Outbreak       (Event / Conflict)
syn:E004  — NATO Vilnius Summit            (Event / Meeting)
syn:E005  — UN Security Council Sudan Vote (Event / PoliticalEvent)
syn:E006  — Sahel Coup Wave                (Event / PoliticalEvent)

syn:A001 … syn:A050  — Article nodes (BBC Monitoring articles, synthetic)
```

---

## Eval set

```json
[
  {
    "id": "eval-001",
    "intent": "count",
    "difficulty": "easy",
    "question": "How many articles in the graph mention Ukraine?",
    "expected_cypher": "MATCH (a:Article)-[:MENTIONED_IN|HAS_PLACE*1..2]-(l:Location {rdfs__label: $location})\nRETURN count(DISTINCT a) AS total\nLIMIT 1",
    "expected_params": { "location": "Ukraine" },
    "expected_node_ids": [],
    "expected_row_count": 1,
    "notes": "Tests basic count + entity resolution to a Location node. expected_node_ids is empty because the result is a scalar, not nodes."
  },

  {
    "id": "eval-002",
    "intent": "count",
    "difficulty": "easy",
    "question": "How many distinct organizations are linked to Russia in the knowledge graph?",
    "expected_cypher": "MATCH (o:Organization)-[r]-(l:Location {rdfs__label: $location})\nRETURN count(DISTINCT o) AS total\nLIMIT 1",
    "expected_params": { "location": "Russia" },
    "expected_node_ids": [],
    "expected_row_count": 1,
    "notes": "Tests that the model uses a generic relationship scan rather than hardcoding a specific predicate."
  },

  {
    "id": "eval-003",
    "intent": "count",
    "difficulty": "medium",
    "question": "How many events in the graph are classified as military actions?",
    "expected_cypher": "MATCH (e:Event)\nWHERE e.sem__eventType = $event_type\nRETURN count(e) AS total\nLIMIT 1",
    "expected_params": { "event_type": "MilitaryAction" },
    "expected_node_ids": [],
    "expected_row_count": 1,
    "notes": "Tests use of the sem:eventType property. The model must know to filter on the property rather than a label."
  },

  {
    "id": "eval-004",
    "intent": "count",
    "difficulty": "hard",
    "question": "How many people in the graph have held a position in a Russian government body?",
    "expected_cypher": "MATCH (p:Person)-[:POSITION_HELD]->(r:Role)<-[:HAS_ROLE]-(gb:GovernmentBody)-[:LOCATED_IN]->(l:Location {rdfs__label: $location})\nRETURN count(DISTINCT p) AS total\nLIMIT 1",
    "expected_params": { "location": "Russia" },
    "expected_node_ids": [],
    "expected_row_count": 1,
    "notes": "Three-hop query. Tests whether the model handles path through Role to GovernmentBody without a cartesian product. Common failure: MATCH (p:Person)-[:POSITION_HELD]->(gb:GovernmentBody) skipping the Role intermediary."
  },

  {
    "id": "eval-005",
    "intent": "neighborhood",
    "difficulty": "easy",
    "question": "Show me all entities directly connected to the Wagner Group",
    "expected_cypher": "MATCH (o:Organization {rdfs__label: $org_name})-[r]-(n)\nRETURN o, r, n\nLIMIT 100",
    "expected_params": { "org_name": "Wagner Group" },
    "expected_node_ids": ["syn:O002", "syn:P003", "syn:O001", "syn:L003", "syn:L004", "syn:E001", "syn:E002"],
    "expected_row_count": null,
    "notes": "Seed entity: syn:O002 (Wagner Group). Tests entity resolution of 'Wagner Group' — common failure on synthetic graph is matching Wagner as a Person (composer). Disambiguation threshold matters here."
  },

  {
    "id": "eval-006",
    "intent": "neighborhood",
    "difficulty": "easy",
    "question": "What events involve Volodymyr Zelensky?",
    "expected_cypher": "MATCH (p:Person {rdfs__label: $name})-[:HAS_ACTOR|sem__hasActor]-(e:Event)\nRETURN p, e\nLIMIT 50",
    "expected_params": { "name": "Volodymyr Zelensky" },
    "expected_node_ids": ["syn:P002", "syn:E004"],
    "expected_row_count": null,
    "notes": "Tests relationship directionality — sem:hasActor goes Event→Person so the query needs undirected or reversed traversal."
  },

  {
    "id": "eval-007",
    "intent": "neighborhood",
    "difficulty": "medium",
    "question": "What organizations are operating in the Sahel region?",
    "expected_cypher": "MATCH (o:Organization)-[r:HAS_PLACE|LOCATED_IN|OPERATES_IN]-(l:Location)\nWHERE l.rdfs__label IN $sahel_countries\nRETURN DISTINCT o, r, l\nLIMIT 100",
    "expected_params": { "sahel_countries": ["Mali", "Burkina Faso", "Niger", "Chad", "Sudan"] },
    "expected_node_ids": ["syn:O002", "syn:O005", "syn:O004", "syn:L003", "syn:L004", "syn:L005", "syn:L006"],
    "expected_row_count": null,
    "notes": "Tests multi-value parameter handling. 'Sahel region' is not a single node in the synthetic graph — the model must expand it to constituent countries. Good example of where entity linking fails silently: if 'Sahel' resolves to nothing, the query returns empty without error."
  },

  {
    "id": "eval-008",
    "intent": "neighborhood",
    "difficulty": "medium",
    "question": "Which articles were sourced from Iranian state media?",
    "expected_cypher": "MATCH (a:Article)-[:ACCORDING_TO|sem__accordingTo]->(m:MediaOrganization)\nWHERE m.rdfs__label = $source OR m.country_of_origin = $country\nRETURN DISTINCT a, m\nLIMIT 100",
    "expected_params": { "source": "Iranian State Broadcasting", "country": "Iran" },
    "expected_node_ids": ["syn:O008"],
    "expected_row_count": null,
    "notes": "Tests use of sem:accordingTo for source attribution. The OR clause handles cases where the article records source org name vs. country. The model should not use MATCH (a:Article {source: 'Iran'}) — that property doesn't exist."
  },

  {
    "id": "eval-009",
    "intent": "neighborhood",
    "difficulty": "hard",
    "question": "Show me everyone who made a statement about the Sudan conflict",
    "expected_cypher": "MATCH (e:Event {rdfs__label: $event})<-[:sem__hasActor|HAS_ACTOR]-(stmt:Event {sem__eventType: 'Statement'})<-[:sem__hasActor|HAS_ACTOR]-(p:Person)\nRETURN DISTINCT p, stmt\nLIMIT 50",
    "expected_params": { "event": "Sudan Civil War Outbreak" },
    "expected_node_ids": ["syn:P005", "syn:E003"],
    "expected_row_count": null,
    "notes": "Tests that the model understands Statement events are themselves modelled as Event nodes with sem:accordingTo or sem:hasActor, not as a direct property. Common failure: treating statements as a string property on the event."
  },

  {
    "id": "eval-010",
    "intent": "path",
    "difficulty": "medium",
    "question": "What is the connection between the Wagner Group and the Russian Ministry of Defence?",
    "expected_cypher": "MATCH path = shortestPath(\n  (a:Organization {rdfs__label: $org_a})-[*..6]-(b:GovernmentBody {rdfs__label: $org_b})\n)\nRETURN path\nLIMIT 1",
    "expected_params": { "org_a": "Wagner Group", "org_b": "Russian Ministry of Defence" },
    "expected_node_ids": ["syn:O002", "syn:O001", "syn:P003", "syn:P006"],
    "expected_row_count": 1,
    "notes": "Classic path query. The model must use both Organization and GovernmentBody labels. A common error is using only one label type or setting max hops too low (..2) and missing indirect paths."
  },

  {
    "id": "eval-011",
    "intent": "path",
    "difficulty": "medium",
    "question": "How are Emmanuel Macron and Volodymyr Zelensky connected in the graph?",
    "expected_cypher": "MATCH path = shortestPath(\n  (a:Person {rdfs__label: $person_a})-[*..6]-(b:Person {rdfs__label: $person_b})\n)\nRETURN path\nLIMIT 1",
    "expected_params": { "person_a": "Emmanuel Macron", "person_b": "Volodymyr Zelensky" },
    "expected_node_ids": ["syn:P004", "syn:P002", "syn:O003", "syn:E004"],
    "expected_row_count": 1,
    "notes": "Both entities should resolve via entity linking. The expected path goes through NATO and the Vilnius Summit. If Macron resolves to a French political party node instead, this fails at entity linking, not Cypher generation."
  },

  {
    "id": "eval-012",
    "intent": "path",
    "difficulty": "hard",
    "question": "What is the shortest path between the UN Security Council and the conflict in Sudan?",
    "expected_cypher": "MATCH path = shortestPath(\n  (a:GovernmentBody {rdfs__label: $body})-[*..8]-(b:Event {rdfs__label: $event})\n)\nRETURN path\nLIMIT 1",
    "expected_params": { "body": "UN Security Council", "event": "Sudan Civil War Outbreak" },
    "expected_node_ids": ["syn:O004", "syn:E003", "syn:E005"],
    "expected_row_count": 1,
    "notes": "Tests that 'UN Security Council' resolves to a GovernmentBody, not Organization. A common failure: entity linking returns the United Nations (syn:O004) rather than a UN Security Council node — the synthetic graph may need to include a distinct GovernmentBody node for the SC."
  },

  {
    "id": "eval-013",
    "intent": "path",
    "difficulty": "hard",
    "question": "How is Yevgeny Prigozhin connected to Vladimir Putin?",
    "expected_cypher": "MATCH path = shortestPath(\n  (a:Person {rdfs__label: $person_a})-[*..6]-(b:Person {rdfs__label: $person_b})\n)\nRETURN path\nLIMIT 5",
    "expected_params": { "person_a": "Yevgeny Prigozhin", "person_b": "Vladimir Putin" },
    "expected_node_ids": ["syn:P003", "syn:P001", "syn:O002", "syn:O001", "syn:E001"],
    "expected_row_count": null,
    "notes": "LIMIT 5 rather than 1 — there are multiple meaningful paths (via Wagner, via the Mutiny event, via government ties). Tests whether the model clips to 1 result when the question implies multiple paths are interesting."
  },

  {
    "id": "eval-014",
    "intent": "aggregation",
    "difficulty": "easy",
    "question": "Which countries appear most frequently as locations of events in the graph?",
    "expected_cypher": "MATCH (e:Event)-[:HAS_PLACE|sem__hasPlace]->(l:Location)\nRETURN l.rdfs__label AS country, count(e) AS event_count\nORDER BY event_count DESC\nLIMIT 10",
    "expected_params": {},
    "expected_node_ids": ["syn:L001", "syn:L002", "syn:L003"],
    "expected_row_count": 10,
    "notes": "The top-3 by event count in the synthetic graph should be Russia, Ukraine, Sudan. Tests ORDER BY DESC and that the model doesn't try to compute this as a Python post-processing step."
  },

  {
    "id": "eval-015",
    "intent": "aggregation",
    "difficulty": "easy",
    "question": "Which organizations are mentioned in the most articles?",
    "expected_cypher": "MATCH (o:Organization)<-[:MENTIONED_IN|HAS_ACTOR*1..2]-(a:Article)\nRETURN o.rdfs__label AS org, count(DISTINCT a) AS article_count\nORDER BY article_count DESC\nLIMIT 10",
    "expected_params": {},
    "expected_node_ids": ["syn:O003", "syn:O004", "syn:O002"],
    "expected_row_count": 10,
    "notes": "Uses DISTINCT article count to avoid double-counting articles that mention the org multiple times. A common failure: the model uses count(a) without DISTINCT, inflating counts for well-covered orgs."
  },

  {
    "id": "eval-016",
    "intent": "aggregation",
    "difficulty": "medium",
    "question": "What are the most common event types in the graph?",
    "expected_cypher": "MATCH (e:Event)\nRETURN e.sem__eventType AS event_type, count(e) AS total\nORDER BY total DESC\nLIMIT 10",
    "expected_params": {},
    "expected_node_ids": [],
    "expected_row_count": 10,
    "notes": "Tests knowledge of the sem__eventType property name (shortened from sem:eventType by n10s). A common failure: the model uses e.eventType or e.type, neither of which exists in the n10s-ingested schema."
  },

  {
    "id": "eval-017",
    "intent": "aggregation",
    "difficulty": "hard",
    "question": "Which source countries produce the most articles covering military events?",
    "expected_cypher": "MATCH (a:Article)-[:ACCORDING_TO|sem__accordingTo]->(m:MediaOrganization)\nMATCH (a)-[:MENTIONED_IN|HAS_ACTOR*1..2]-(e:Event)\nWHERE e.sem__eventType IN $military_types\nRETURN m.country_of_origin AS source_country, count(DISTINCT a) AS article_count\nORDER BY article_count DESC\nLIMIT 10",
    "expected_params": { "military_types": ["MilitaryAction", "Conflict", "ArmedConflict"] },
    "expected_node_ids": [],
    "expected_row_count": 10,
    "notes": "Two MATCH chains joined via the Article node. Tests whether the model avoids a cartesian product between the two MATCH clauses by using separate MATCH statements with a shared binding (a). A WITH between the MATCHes would also be acceptable."
  },

  {
    "id": "eval-018",
    "intent": "filter",
    "difficulty": "easy",
    "question": "Find all events that occurred in Africa in 2023",
    "expected_cypher": "MATCH (e:Event)-[:HAS_PLACE|sem__hasPlace]->(l:Location)\nWHERE l.continent = $continent\n  AND e.sem__hasTime >= date($start)\n  AND e.sem__hasTime < date($end)\nRETURN e, l\nLIMIT 100",
    "expected_params": { "continent": "Africa", "start": "2023-01-01", "end": "2024-01-01" },
    "expected_node_ids": ["syn:E002", "syn:E003", "syn:E006"],
    "expected_row_count": null,
    "notes": "Tests date range filtering using Neo4j date() function. Alternative: filter by Location nodes that have a continent property. The synthetic graph must include a continent property on Location nodes for this query to work — note this as a schema requirement."
  },

  {
    "id": "eval-019",
    "intent": "filter",
    "difficulty": "easy",
    "question": "Show me all people who currently hold or have held a senior position in the Russian government",
    "expected_cypher": "MATCH (p:Person)-[:POSITION_HELD]->(r:Role)<-[:HAS_ROLE]-(gb:GovernmentBody)\nWHERE gb.rdfs__label CONTAINS $gov_keyword OR gb.country = $country\nRETURN DISTINCT p, r, gb\nLIMIT 50",
    "expected_params": { "gov_keyword": "Russian", "country": "Russia" },
    "expected_node_ids": ["syn:P001", "syn:P006", "syn:O001"],
    "expected_row_count": null,
    "notes": "Tests CONTAINS string matching for partial label match ('Russian Ministry of Defence', 'Russian Federal Security Service', etc.). The model should NOT use equality (=) here."
  },

  {
    "id": "eval-020",
    "intent": "filter",
    "difficulty": "medium",
    "question": "Find all agreements or treaties involving China that were reported in the past year",
    "expected_cypher": "MATCH (e:Event)-[:HAS_PLACE|sem__hasPlace|HAS_ACTOR|sem__hasActor]-(l)\nWHERE (l:Location AND l.rdfs__label = $country OR l:Organization AND l.rdfs__label = $country)\n  AND e.sem__eventType IN $agreement_types\n  AND e.sem__hasTime >= date($cutoff)\nRETURN DISTINCT e\nLIMIT 100",
    "expected_params": {
      "country": "China",
      "agreement_types": ["Agreement", "Partnership", "Treaty"],
      "cutoff": "2025-05-06"
    },
    "expected_node_ids": ["syn:L010"],
    "expected_row_count": null,
    "notes": "China can appear as a Location OR as an Organization (People's Republic of China) in the graph — the query must handle both. The cutoff date should be parameterised, not hardcoded, so the eval can be re-run at any time."
  },

  {
    "id": "eval-021",
    "intent": "filter",
    "difficulty": "hard",
    "question": "Show me all IRGC-affiliated individuals mentioned in articles from non-Iranian sources",
    "expected_cypher": "MATCH (p:Person)-[:MEMBER_OF|AFFILIATED_WITH]->(o:Organization {rdfs__label: $org})\nMATCH (p)<-[:HAS_ACTOR|MENTIONED_IN*1..2]-(a:Article)-[:ACCORDING_TO|sem__accordingTo]->(m:MediaOrganization)\nWHERE m.country_of_origin <> $exclude_country\nRETURN DISTINCT p, a, m\nLIMIT 100",
    "expected_params": { "org": "IRGC", "exclude_country": "Iran" },
    "expected_node_ids": ["syn:O007"],
    "expected_row_count": null,
    "notes": "Tests negation filter (<>). Also tests that 'IRGC' resolves correctly — in the synthetic graph the node is 'IRGC'; in real data it may be 'Islamic Revolutionary Guard Corps' or 'Sepah'. Entity linking disambiguation is the most likely failure mode."
  },

  {
    "id": "eval-022",
    "intent": "comparison",
    "difficulty": "easy",
    "question": "Compare the number of events associated with Russia versus Ukraine",
    "expected_cypher": "MATCH (e:Event)-[:HAS_PLACE|sem__hasPlace|HAS_ACTOR|sem__hasActor]-(l:Location)\nWHERE l.rdfs__label IN $countries\nRETURN l.rdfs__label AS country, count(DISTINCT e) AS event_count\nORDER BY event_count DESC\nLIMIT 10",
    "expected_params": { "countries": ["Russia", "Ukraine"] },
    "expected_node_ids": ["syn:L001", "syn:L002"],
    "expected_row_count": 2,
    "notes": "The simplest comparison: two rows, one per country. Tests that the model uses IN $countries rather than two separate queries or a UNION. A common failure: the model generates two COUNT queries and tries to subtract them."
  },

  {
    "id": "eval-023",
    "intent": "comparison",
    "difficulty": "medium",
    "question": "Which topics appear in articles from both Russian state media and Western news sources?",
    "expected_cypher": "MATCH (a1:Article)-[:ACCORDING_TO|sem__accordingTo]->(m1:MediaOrganization {media_alignment: $source_a})\nMATCH (a1)-[:MENTIONED_IN|HAS_ACTOR*1..2]-(topic)\nMATCH (a2:Article)-[:ACCORDING_TO|sem__accordingTo]->(m2:MediaOrganization {media_alignment: $source_b})\nMATCH (a2)-[:MENTIONED_IN|HAS_ACTOR*1..2]-(topic)\nRETURN DISTINCT topic\nLIMIT 50",
    "expected_params": { "source_a": "Russian state", "source_b": "Western" },
    "expected_node_ids": [],
    "expected_row_count": null,
    "notes": "Tests whether the synthetic graph includes a media_alignment property on MediaOrganization nodes — add this to the synthetic schema spec if it does not. The shared variable (topic) across two MATCH chains is the correct pattern; the model may instead try an INTERSECT which does not exist in Cypher."
  },

  {
    "id": "eval-024",
    "intent": "comparison",
    "difficulty": "medium",
    "question": "Compare how often military organizations versus political organizations are covered across all articles",
    "expected_cypher": "MATCH (o:Organization)<-[:MENTIONED_IN|HAS_ACTOR*1..2]-(a:Article)\nRETURN o.organization_type AS org_type, count(DISTINCT a) AS article_count\nORDER BY article_count DESC\nLIMIT 20",
    "expected_params": {},
    "expected_node_ids": [],
    "expected_row_count": null,
    "notes": "Requires an organization_type property on Organization nodes (values: 'military', 'political', 'ngo', etc.). Note this as a synthetic schema requirement. If the property doesn't exist, the model may try to use labels or CONTAINS on the name — both are worse but shouldn't fail silently."
  },

  {
    "id": "eval-025",
    "intent": "comparison",
    "difficulty": "hard",
    "question": "Which locations appear in articles from more than three different source countries?",
    "expected_cypher": "MATCH (l:Location)<-[:HAS_PLACE|sem__hasPlace|MENTIONED_IN*1..2]-(a:Article)\nMATCH (a)-[:ACCORDING_TO|sem__accordingTo]->(m:MediaOrganization)\nWHERE m.country_of_origin IS NOT NULL\nWITH l, count(DISTINCT m.country_of_origin) AS source_country_count\nWHERE source_country_count > $threshold\nRETURN l.rdfs__label AS location, source_country_count\nORDER BY source_country_count DESC\nLIMIT 20",
    "expected_params": { "threshold": 3 },
    "expected_node_ids": ["syn:L001", "syn:L002", "syn:L003"],
    "expected_row_count": null,
    "notes": "Tests WITH + post-aggregation filter — this is the correct pattern for 'more than N' after a GROUP BY. A common failure: the model puts the threshold filter in the initial WHERE clause before the WITH, which causes a syntax error. Second common failure: using count(m.country_of_origin) without DISTINCT, counting articles rather than distinct source countries."
  }
]
```

---

## Synthetic schema requirements surfaced by this eval set

These properties must exist on synthetic graph nodes for the eval set to run correctly.
Flag them to DE before generating the synthetic data.

| Node type | Required property | Values / format | First needed in |
|---|---|---|---|
| `Location` | `continent` | `"Africa"`, `"Europe"`, etc. | eval-018 |
| `Location` | `rdfs__label` | Full English name | all |
| `MediaOrganization` | `country_of_origin` | ISO country name | eval-008, 021, 023, 025 |
| `MediaOrganization` | `media_alignment` | `"Russian state"`, `"Western"`, `"Chinese state"` etc. | eval-023 |
| `Organization` | `organization_type` | `"military"`, `"political"`, `"ngo"` | eval-024 |
| `Event` | `sem__eventType` | SEM event type string | eval-003, 016, 017, 020 |
| `Event` | `sem__hasTime` | Neo4j `date()` | eval-018, 020 |

---

## Failure mode log

Update this table each time you run the eval set.

| Eval ID | Run date | Status | Failure mode | Root cause | Fixed in |
|---|---|---|---|---|---|
| *(none yet)* | | | | | |
