# Architecture Diagrams

Render in GitHub, VS Code (Markdown Preview Mermaid Support extension), or paste into [mermaid.live](https://mermaid.live).

---

## 1. Azure Deployment Topology

```mermaid
flowchart TD
    classDef browser  fill:#1a1a2e,stroke:#4e79a7,color:#e0e0f0
    classDef public   fill:#023e8a,stroke:#0077b6,color:#fff
    classDef app      fill:#0077b6,stroke:#023e8a,color:#fff
    classDef data     fill:#1b4332,stroke:#2d6a4f,color:#fff
    classDef ai       fill:#560bad,stroke:#7209b7,color:#fff
    classDef xcut     fill:#495057,stroke:#343a40,color:#fff

    subgraph BROWSER["Browser"]
        direction LR
        GP["Graph Pane\nCosmograph WebGL"]
        MP["Map Pane\ndeck.gl"]
        SP["Synthesis Pane\nentity spans"]
    end

    subgraph PUBLIC["Public Tier"]
        FD["Azure Front Door + WAF\nglobal edge · TLS · DDoS · canary"]
        SWA["Azure Static Web Apps\nReact + Vite"]
    end

    subgraph APP["Application Tier · Azure Container Apps"]
        direction LR
        API["agent-api\nFastAPI\nmin 1 · max 10 replicas\nHTTP concurrency scaling"]
        WK["worker\nKEDA on Service Bus\nasync exports\nembedding refresh"]
    end

    subgraph DATA["Data Tier · Private Endpoints Only"]
        direction LR
        NEO["Neo4j AuraDB\n+ GDS + APOC\nVNet peering"]
        SRCH["Azure AI Search\nStandard · semantic ranker\nschema-descriptions index\nnode-index"]
        PG["PostgreSQL\nFlexible Server\nusers · saved queries\naudit log"]
        BLOB["ADLS Gen2\nraw docs\nembedding cache\nsubgraph snapshots"]
        RDS["Redis\nquery result cache\nsession state\nrate limits"]
    end

    subgraph AI["AI Tier · Same Region as Container Apps"]
        direction LR
        OAI["Azure OpenAI\nGPT-4.1 — Cypher generation\nGPT-4.1-mini — entity linking\nsynth · intent classification\ntext-embedding-3-large"]
        ACS["Azure AI Content Safety\nuser input screening"]
    end

    subgraph XCUT["Cross-Cutting"]
        direction LR
        MI["Managed Identity\nno connection strings\nin env vars"]
        KV["Key Vault\nNeo4j URI + password\nRedis access key"]
        MON["App Insights\n+ Log Analytics\nper-run trace:\nquestion · Cypher · retries\nlatency · node count"]
    end

    BROWSER -- "HTTPS" --> FD
    FD -- "/ → " --> SWA
    FD -- "/api/* → " --> API
    SWA -. "serves" .-> BROWSER

    API -- "Cypher + GDS" --> NEO
    API -- "schema + entity search" --> SRCH
    API -- "result cache" --> RDS
    API -- "LLM calls" --> OAI
    API -- "input check" --> ACS
    API -- "metadata writes" --> PG
    WK -- "raw docs · snapshots" --> BLOB
    WK -- "embedding refresh" --> SRCH
    WK -- "re-embed" --> OAI

    API -- "traces" --> MON
    API -- "token exchange" --> MI
    MI -- "passwordless" --> OAI
    MI -- "passwordless" --> SRCH
    MI -- "passwordless" --> BLOB
    KV -- "secrets at startup" --> API

    class BROWSER browser
    class FD,SWA public
    class API,WK app
    class NEO,SRCH,PG,BLOB,RDS data
    class OAI,ACS ai
    class MI,KV,MON xcut
```

---

## 2. Agent Loop Pipeline

```mermaid
flowchart TD
    classDef step    fill:#1a1a2e,stroke:#4e79a7,color:#e0e0f0
    classDef gate    fill:#2d6a4f,stroke:#1b4332,color:#fff
    classDef ext     fill:#343a40,stroke:#495057,color:#adb5bd,font-size:11px
    classDef result  fill:#023e8a,stroke:#0077b6,color:#fff
    classDef fail    fill:#7f1d1d,stroke:#991b1b,color:#fff

    Q(["User Question"])

    subgraph LOOP["Agent Loop · agent-api"]
        SR["①  Schema Retrieval\nhybrid BM25 + vector\ntop-8 schema docs → compact fragment"]
        EL["②  Entity Linking\nextract mentions · hybrid search top-5\nauto-resolve or flag for disambiguation"]
        DGATE{"disambiguation\nneeded?"}
        IC["③  Intent Classification\ncount · path · neighborhood\naggregation · filter · comparison"]
        CG["④  Cypher Generation\nschema fragment + entity bindings\n+ intent-matched few-shot examples\n→ JSON {cypher, params, rationale}"]

        subgraph VG["⑤  Validation Gates (in order)"]
            V1["① no write clauses"]
            V2["② no unlabeled MATCH"]
            V3["③ LIMIT present — auto-append if missing"]
            V4["④ tenant WHERE injection\n(never trusted to the LLM)"]
            V5["⑤ EXPLAIN against Neo4j\n(syntax + schema check, free)"]
            V1 --> V2 --> V3 --> V4 --> V5
        end

        EX["⑥  Execute\ntimeout 8 s · row cap 500"]
        EGATE{"failed?"}
        SC["Self-Correction\nretry with error + original Cypher\n(once only)"]
        SS["⑦  Subgraph Shaping\nseed nodes → 1-hop expansion\ntenant-filtered · cap 500 nodes"]
        GDS["⑧  GDS Stats — server-side\nWCC · Louvain · degree distribution\ncached by subgraph hash · ~200–500 ms"]
        PA["⑨  Property Aggregation\nper label: count · top-N · min/max/median\nper rel type: count · weight stats"]
        SY["⑩  LLM Synthesis\n1–2 paragraphs · max 150 words\nlead with direct answer\nentity_spans for click-to-highlight"]
        GCHECK{"grounding\ncheck"}
    end

    DISAMBIG(["Disambiguation UI\nreturn candidates to user"])
    HARDFAIL(["Structured error\n'here's what I tried and why'\n— no third attempt"])
    OK(["Subgraph + Stats +\nSynthesis → Frontend"])
    WARN(["Result + grounding\nwarning flag"])

    %% External service annotations
    SRCH_SR["Azure AI Search\nschema-descriptions index"]:::ext
    SRCH_EL["Azure AI Search\nnode-index"]:::ext
    OAI_EL["OpenAI mini\nmention extraction"]:::ext
    OAI_IC["OpenAI mini\nintent classification"]:::ext
    OAI_CG["OpenAI frontier\nCypher generation"]:::ext
    NEO_EX["Neo4j\nEXPLAIN + execute"]:::ext
    NEO_SC["OpenAI frontier\nself-correction"]:::ext
    NEO_SS["Neo4j\n1-hop expansion"]:::ext
    NEO_GDS["Neo4j GDS\nWCC · Louvain · degree"]:::ext
    OAI_SY["OpenAI mini\nsynthesis"]:::ext

    Q --> SR
    SR -. "hybrid search" .-> SRCH_SR
    SR --> EL
    EL -. "mention extract" .-> OAI_EL
    EL -. "entity search" .-> SRCH_EL
    EL --> DGATE
    DGATE -- "yes" --> DISAMBIG
    DGATE -- "no" --> IC
    IC -. "classify" .-> OAI_IC
    IC --> CG
    CG -. "generate" .-> OAI_CG
    CG --> VG
    VG -. "EXPLAIN" .-> NEO_EX
    VG --> EX
    EX -. "execute" .-> NEO_EX
    EX --> EGATE
    EGATE -- "fail · attempt 1" --> SC
    SC -. "retry" .-> NEO_SC
    SC -- "corrected Cypher" --> VG
    EGATE -- "fail · attempt 2" --> HARDFAIL
    EGATE -- "ok" --> SS
    SS -. "expand" .-> NEO_SS
    SS --> GDS
    GDS -. "project + algorithms\n+ drop projection" .-> NEO_GDS
    GDS --> PA
    PA --> SY
    SY -. "synthesise" .-> OAI_SY
    SY --> GCHECK
    GCHECK -- "pass" --> OK
    GCHECK -- "entities or numbers\ndon't match subgraph" --> WARN

    class SR,EL,IC,CG,VG,EX,SC,SS,GDS,PA,SY step
    class DGATE,EGATE,GCHECK gate
    class OK,DISAMBIG result
    class HARDFAIL,WARN fail
```

---

## 3. Frontend State — Selection Bus

```mermaid
flowchart LR
    classDef pane   fill:#1a1a2e,stroke:#4e79a7,color:#e0e0f0
    classDef store  fill:#023e8a,stroke:#0077b6,color:#fff
    classDef action fill:#2d6a4f,stroke:#1b4332,color:#fff

    subgraph STORE["Zustand Store (single source of truth)"]
        direction TB
        SEL["selection\n{ nodeIds: Set\n  edgeIds: Set\n  source: graph|map|text }"]
        SUB["subgraph\n{ nodes, edges\n  stats, synthesis }"]
        QRY["query\n{ text, status\n  cypher, retryCount }"]
        HIST["history\n{ queries[], index }"]
        FLT["filters\n{ nodeTypes, edgeTypes\n  dateRange, geoBounds }"]
    end

    GP["Graph Pane\nCosmograph WebGL"]:::pane
    MP["Map Pane\ndeck.gl"]:::pane
    SP["Synthesis Pane\nentity spans"]:::pane

    GP -- "click node\nsetSelection(id, 'graph')" --> SEL
    MP -- "click marker\nsetSelection(id, 'map')" --> SEL
    SP -- "click span\nsetSelection(id, 'text')" --> SEL

    SEL -- "source≠'graph'\nhighlight + focus" --> GP
    SEL -- "source≠'map'\npan + pulse marker" --> MP
    SEL -- "source≠'text'\nscroll + highlight span" --> SP

    SUB -- "nodes + edges" --> GP
    SUB -- "geo nodes" --> MP
    SUB -- "synthesis + entity_spans\nstats bar" --> SP

    note["source field prevents\nfeedback loops between panes"]
    SEL -.-> note

    class SEL,SUB,QRY,HIST,FLT store
```
