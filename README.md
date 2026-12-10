# CIROH AI Bot v2

CIROH AI Bot v2 is a multi-source Retrieval-Augmented Generation (RAG) system designed to provide access to CIROH knowledge distributed across documentation, scientific publications, HydroShare resources, and software repositories.

The project represents these sources through a common artifact–chunk data model, stores summaries, metadata, and embeddings in PostgreSQL with pgvector, and supports complementary hierarchical retrieval strategies. The repository also contains an experimental RAG notebook, a FastAPI service and chat frontend, and an incremental synchronization system for CIROH Hub, GitHub, and HydroShare.

> **Development status:** The experimental notebook, application backend, and synchronization subsystem coexist in this repository. Their consolidation into a shared retrieval engine and a canonical database initialization workflow is still in progress. The presence of synchronization scripts does not establish that a scheduled job is running or that all database migrations have been applied to a deployed instance.

## Contents

- [Run the chatbot locally](#run-the-chatbot-locally)
- [Repository scope](#1-repository-scope)
- [Knowledge sources and data model](#2-knowledge-sources)
- [Source ingestion and database population](#4-source-ingestion-ciroh-hub)
- [Retrieval strategies](#14-rag-pipeline)
- [Live MCP enrichment](#19-live-mcp-enrichment)
- [Experimental evaluation](#20-experimental-evaluation)
- [Source synchronization](#21-source-synchronization)
- [Database schema and migrations](#22-database-schema-and-migrations)
- [Architecture and development status](#23-end-to-end-architecture)

## Run the chatbot locally

The application setup uses Python 3.12, Node.js 18 or newer, an OpenAI API key, and access to a compatible PostgreSQL database with pgvector. Use only an authorized development or operational database. Do not use the frozen dissertation database for synchronization or schema migration.

### 1. Environment

From the repository root, create a local configuration file using the provided template:

```bash
cp .env.example .env
```

Set `POSTGRES_HOST`, `POSTGRES_DB`, `POSTGRES_SCHEMA`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `PGSSLMODE`, `OPENAI_API_KEY`, and `EMBEDDING_MODEL` for the intended environment. The template uses `POSTGRES_DB=ciroh`, `POSTGRES_SCHEMA=CIROH_AIBot`, `PGSSLMODE=require`, and `EMBEDDING_MODEL=text-embedding-3-large`. `ANSWER_MODEL` and the optional `ROUTER_MODEL` control the application models.

For the existing backend launch workflow, also provide the environment configuration in `backend/rag/.env`:

```bash
cp .env backend/rag/.env
```

Never commit real `.env` files, database passwords, API keys, or access tokens. Obtain shared database connection details through the project team. The synchronization subsystem has its own separate `.env.example` and configuration; do not assume that its database target is the same as the chatbot's.

### 2. Backend API

From the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cd backend/rag
uvicorn main:app --reload --port 8000
```

The API runs at http://127.0.0.1:8000 and exposes `POST /ask`.

CLI check from `backend/rag/` with the configured database and model credentials:

```bash
python ask.py "What is NextGen In A Box?"
```

This check uses the configured database and may incur API costs.

### 3. Chat frontend

In a second terminal, from the repository root:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000 (or the address printed by Vite). The chat opens from an icon into a docked side panel. Answers may take time, particularly when hybrid retrieval or optional MCP calls are used.

---

## 1. Repository scope

```text
backend/
├── database/
│   ├── CIROH-Hub/
│   ├── json/
│   ├── GitHub_CodeRepos.ipynb
│   ├── HydroShare_Datasets.ipynb
│   ├── HydroShare-CIROH-Components.ipynb
│   ├── PopulateDB.ipynb
│   ├── schema.sql
│   └── database.py
└── rag/
    ├── RAG_Pipeline.ipynb
    ├── ask.py
    ├── main.py
    ├── test_ask_mcp_enrichment.py
    └── tests_results/
        ├── historical/
        ├── general_58_questions/
        └── rubric_3_questions/

frontend/                      # Chat user interface

docuhub_sync_system/           # Incremental source synchronization
├── README.md
├── Andres_implementation/     # Synchronization DB loader, schema, migrations
├── dashboard/                 # Operator API and frontend
├── github_repository_sync.py
├── hydroshare_sync.py
├── run_full_docuhub_refresh.py
├── apply_prepared_sync.py
└── ...
```

The notebooks under `backend/database/` support original source acquisition, inspection, normalization, and database population. The experimental notebook under `backend/rag/` supports retrieval development and systematic comparison. `ask.py` implements the application-facing retrieval and answer-generation path, exposed through `main.py`. The separate `docuhub_sync_system/` subsystem implements incremental synchronization and database reconciliation for three source families.

## 2. Knowledge sources

The knowledge base integrates four main CIROH information sources:

1. **CIROH Hub** documentation and related pages.
2. **Scientific publications**, including publication metadata and paper content.
3. **HydroShare resources**, including resources listed in the CIROH Research Portal.
4. **GitHub code repositories**, including repository metadata and selected documentation files.

Although their structures and metadata differ, all four are normalized into a common representation based on artifacts and chunks.

```mermaid
flowchart TD
    H[CIROH Hub] --> N[Common artifact-chunk representation]
    P[Scientific publications] --> N
    D[HydroShare resources] --> N
    G[GitHub code repositories] --> N
```

## 3. Artifact–chunk data model

An **artifact** represents a complete knowledge resource: a CIROH Hub webpage, scientific publication, HydroShare resource, or GitHub repository. Each artifact can contain one or more **chunks**, which provide more granular units of information for retrieval. Artifacts provide document- or resource-level context, while chunks provide more specific evidence. The model can represent artifact and chunk hierarchies through parent identifiers.

```mermaid
flowchart TD
    A[Artifact] --> S[Summary]
    A --> M[Metadata]
    A --> E[Artifact embedding]
    A --> C[Chunks]
    C --> C1[Chunk 1]
    C --> C2[Chunk 2]
    C --> CN[Additional chunks]
    C1 --> CE1[Chunk embedding]
    C2 --> CE2[Chunk embedding]
```

This hierarchical representation supports retrieval in both directions:

```mermaid
flowchart LR
    A[Artifact] -->|Top-down| C[Chunks]
    C -->|Bottom-up reconstruction| A
```

## 4. Source ingestion: CIROH Hub

CIROH Hub content is downloaded and converted into artifact and chunk representations. The original ingestion pipeline supports content from several physical locations in the Hub source repository:

```text
docs/
blog/
release-notes/
src/pages/
_generated_js_pages/
```

Some pages are implemented as JavaScript rather than standard MDX. Selected pages are converted to MDX and stored under `CIROH-Hub/_generated_js_pages/`. The ingestion logic resolves public CIROH Hub URLs independently of the physical source paths. For example, `CIROH-Hub/_generated_js_pages/contribute.mdx` maps to `https://hub.ciroh.org/contribute/`. Pages under `src/pages/` likewise map to their public paths.

The original ingestion produces `backend/database/json/hub_artifacts.json` and `backend/database/json/hub_chunks.json`.

```mermaid
flowchart TD
    S[CIROH Hub source content] --> D[Docs, blog, release notes and pages]
    S --> J[JavaScript pages]
    J --> M[Convert selected pages to MDX]
    D --> R[Resolve public CIROH Hub paths]
    M --> R
    R --> A[hub_artifacts.json]
    R --> C[hub_chunks.json]
```

The incremental synchronization subsystem additionally detects upstream changes and tracks linked external GitHub README/wiki sources. See [Source synchronization](#21-source-synchronization).

## 5. GitHub repository pipeline

[`GitHub_CodeRepos.ipynb`](backend/database/GitHub_CodeRepos.ipynb) processes CIROH software repositories. Each repository becomes an artifact representing the software resource as a whole. Repository metadata and selected files are used to create chunks containing more specific evidence about implementation, usage, configuration, or documentation.

The original normalized representations are stored in `backend/database/json/coderepo_artifacts.json` and `backend/database/json/coderepo_chunks.json`.

```mermaid
flowchart TD
    G[CIROH GitHub repositories] --> M[Collect repository metadata]
    G --> F[Collect relevant repository files]
    M --> A[coderepo_artifacts.json]
    F --> C[coderepo_chunks.json]
```

[`github_repository_sync.py`](docuhub_sync_system/github_repository_sync.py) adapts repository acquisition and description generation into an incremental component. It uses GitHub's API to discover repositories and retrieve selected content at a commit SHA. This ingestion mechanism is distinct from GitHub MCP, which provides optional live source-code evidence during answer generation.

## 6. HydroShare resource pipeline

[`HydroShare_Datasets.ipynb`](backend/database/HydroShare_Datasets.ipynb) processes HydroShare resource metadata and relevant textual content into artifacts and chunks. Each chunk remains associated with its parent resource. The original normalized outputs are stored under `backend/database/json/`.

[`HydroShare-CIROH-Components.ipynb`](backend/database/HydroShare-CIROH-Components.ipynb) documents the discovery and validation procedure for resources listed in the CIROH Research Portal. It identifies resources across Apps, Datasets, Courses, Presentations, Events, and Notebooks. A resource may appear in multiple categories, so portal classifications are modeled separately from artifact types.

The synchronization implementation in [`hydroshare_sync.py`](docuhub_sync_system/hydroshare_sync.py) uses HydroShare access through `hsclient` and HTTP requests. Public resources do not require an API key. Optional authentication is available for resources requiring credentials. It normalizes resources as type-3 artifacts and tracks their portal memberships.

```mermaid
flowchart TD
    H[HydroShare resources] --> M[Collect resource metadata]
    H --> F[Collect relevant resource files and text]
    H --> D[Discover portal memberships]
    M --> A[HydroShare artifact JSON]
    F --> C[HydroShare chunk JSON]
    D --> P[Portal category memberships]
```

The new lookup and bridge tables are described in [Database schema and migrations](#22-database-schema-and-migrations).

## 7. Scientific publications

Scientific publications use the same artifact–chunk representation. A publication artifact contains document-level information and metadata; its chunks capture more specific information extracted from the paper. This allows publications to participate in retrieval alongside documentation, HydroShare resources, and repositories.

The corresponding artifact and chunk JSON files are stored under `backend/database/json/`. Publication ingestion is supported by the existing data preparation workflow. An incremental publication synchronization pipeline using Zotero MCP is planned; it is not part of the current three-source synchronization subsystem.

```mermaid
flowchart TD
    P[Scientific publications] --> M[Publication metadata]
    P --> T[Publication content]
    M --> A[Publication artifact JSON]
    T --> C[Publication chunk JSON]
```

## 8. Intermediate JSON representation

Before database population, each source is normalized into two JSON structures:

```text
*_artifacts.json
*_chunks.json
```

Artifact files represent complete resources. Chunk files represent the retrieval units associated with those resources. This intermediate representation separates source-specific extraction from database population, allowing an individual ingestion pipeline to evolve without changing the retrieval architecture.

```mermaid
flowchart TD
    S[Source] --> E[Source-specific extraction]
    E --> A[Artifact JSON]
    E --> C[Chunk JSON]
    A --> P[Database population or reconciliation]
    C --> P
    P --> X[Summaries, metadata and embeddings]
    X --> R[RAG retrieval]
```

The synchronization subsystem also produces validated prepared bundles with manifests and checksums for review before database application.

## 9. Database population

[`PopulateDB.ipynb`](backend/database/PopulateDB.ipynb) implements the original workflow for loading normalized outputs from the four source types. The PostgreSQL database stores artifact-level and chunk-level information, including the following:

| Artifact level (`TBLArtifacts`) | Chunk level (`TBLChunks`) |
| --- | --- |
| Artifact type, title, URL | Parent artifact and chunk type |
| Source-specific metadata | Chunk order and text |
| Summary and retrieval metadata | Chunk metadata |
| Artifact embedding | Chunk embedding |
| Active/inactive status and optional parent artifact | Optional parent chunk |

```mermaid
flowchart TD
    A[Artifact JSON files] --> P[Database population]
    C[Chunk JSON files] --> P
    P --> TA[TBLArtifacts]
    P --> TC[TBLChunks]
    TA --> AS[Summary and metadata]
    TA --> AE[Artifact embedding]
    TA --> AI[isActive]
    TC --> CT[Chunk text and metadata]
    TC --> CE[Chunk embedding]
    TC --> CH[Optional parent hierarchy]
```

The synchronization subsystem has a separate incremental database loader in `docuhub_sync_system/Andres_implementation/process_delta.py`. The original initialization workflow and the newer synchronization schema still need to be reconciled. Do not run the original population notebook against an existing operational database as a substitute for reviewed migrations.

## 10. Artifact summaries

Artifact-level summaries provide compact semantic representations of complete resources. They capture the resource's purpose, major topics, relevant entities, technical concepts, and other information useful for semantic retrieval. These summaries are particularly important for Top-down retrieval, which should represent the content and purpose of the complete artifact rather than depend on a single passage.

```mermaid
flowchart TD
    A[Artifact content] --> S[Generate artifact summary]
    M[Source-specific metadata] --> R[Build retrieval representation]
    S --> R
    R --> E[Generate artifact embedding]
```

## 11. Metadata

Metadata is retained at both artifact and chunk levels where appropriate. Available fields differ by source: bibliographic information for publications, page structure for CIROH Hub, resource metadata for HydroShare, and repository metadata for GitHub. The retrieval pipeline uses a normalized representation while retaining source-specific information that helps distinguish or contextualize artifacts.

## 12. Embeddings

Embeddings are generated at two levels. Artifact embeddings represent the broader semantic identity of a resource, while chunk embeddings represent more specific evidence. The current database uses `vector(1792)` columns for both levels; the embedding model and dimensions must be compatible with the stored vectors.

```mermaid
flowchart TD
    A[Artifact] --> AR[Summary and retrieval metadata]
    AR --> AE[Artifact embedding]
    C[Chunk] --> CT[Chunk text and metadata]
    CT --> CE[Chunk embedding]
    AE --> TD[Top-down retrieval]
    CE --> BU[Bottom-up retrieval]
```

## 13. Versioning and the `isActive` field

The design uses `isActive` to support an update-aware knowledge base. Rather than overwriting changed resources in place, the synchronization loader preserves previous artifact versions and their chunks, deactivates replaced versions, and inserts new active versions. Removed resources are soft-deactivated; unchanged resources are left untouched by reconciliation.

```mermaid
flowchart TD
    D[Detect change in source artifact] --> O[Locate current active artifact]
    O --> I[Set previous artifact isActive = false]
    I --> H[Preserve previous artifact and chunks]
    H --> N[Create replacement artifact]
    N --> C[Create new chunks]
    C --> S[Generate or attach summary and metadata]
    S --> E[Generate or reuse embeddings]
    E --> A[Store new active artifact]
```

Retrieval is restricted to active artifacts:

```sql
WHERE isActive = TRUE
```

The newer schema allows an inactive historical artifact and its active replacement to share a URL through a partial unique index over active rows. The original schema file still contains a global URL uniqueness constraint, so the schema definitions must be reconciled before they are used interchangeably.

```mermaid
flowchart LR
    V1[Version 1: inactive] --> H[Historical versions retained]
    V2[Version 2: inactive] --> H
    V3[Version 3: active] --> R[Current retrieval]
```

## 14. RAG pipeline

The experimental retrieval implementation is in [`RAG_Pipeline.ipynb`](backend/rag/RAG_Pipeline.ipynb). It contains Top-down, Bottom-up, and Hybrid strategies, as well as an LLM with Web Search baseline for comparative evaluation. All local retrieval strategies operate on the common artifact–chunk knowledge base.

The application-facing implementation is in [`ask.py`](backend/rag/ask.py), exposed through `POST /ask` in [`main.py`](backend/rag/main.py). It supports Top-down, Bottom-up, and draft Hybrid routing. The two implementations are related but not yet identical.

```mermaid
flowchart TD
    Q[User query] --> E[Query embedding]
    E --> TD[Top-down retrieval]
    E --> BU[Bottom-up retrieval]
    E --> HY[Hybrid retrieval]
```

## 15. Top-down RAG

Top-down follows an artifact-first strategy. It identifies relevant complete resources using artifact embeddings, then searches chunks within those artifacts. This is useful when identifying the relevant document, repository, dataset, or publication is an important part of retrieval.

```mermaid
flowchart TD
    Q[User query] --> E[Query embedding]
    E --> A[Search artifact embeddings]
    A --> S[Select relevant artifacts]
    S --> C[Search chunks within selected artifacts]
    C --> X[Construct retrieval context]
    X --> L[Generate LLM answer]
```

The experimental implementation includes query-scope classification and adaptive artifact pruning. Scope categories include `focused`, `synthesis`, and `exploratory`. Scope classification controls candidate selection within a retrieval path; it is distinct from the Hybrid router's choice between Top-down and Bottom-up.

## 16. Bottom-up RAG

Bottom-up follows an evidence-first strategy. It starts with a global chunk search and reconstructs context through the associated artifacts. This is useful when the strongest matching evidence is contained in a relatively small part of a resource, even if its artifact embedding is not highly ranked.

```mermaid
flowchart TD
    Q[User query] --> E[Query embedding]
    E --> C[Search all chunk embeddings]
    C --> S[Identify strongest evidence]
    S --> A[Identify parent artifacts]
    A --> R[Reconstruct surrounding or hierarchical context]
    R --> X[Construct retrieval context]
    X --> L[Generate LLM answer]
```

The experimental notebook supports source-aware reconstruction, which may include neighboring chunks, ancestor chunks, file continuity, document structure, artifact metadata, and summaries. Not all of these expansion helpers have been ported to the application backend.

## 17. Top-down vs. Bottom-up

The two strategies represent different retrieval assumptions. Neither is expected to dominate for every information need.

```mermaid
flowchart LR
    Q1[Top-down] --> A1[Which artifacts are relevant?]
    A1 --> E1[What evidence inside those artifacts is relevant?]
    Q2[Bottom-up] --> E2[What evidence is relevant?]
    E2 --> A2[Which artifacts and surrounding context explain that evidence?]
```

These complementary assumptions motivate the Hybrid strategy.

## 18. Hybrid RAG

The experimental notebook supports two modes:

- `adaptive`: selects Top-down, Bottom-up, or both based on the information need, with routing confidence and ambiguity used in fallback decisions.
- `dual_evidence`: retrieves evidence through both paths and combines it before answer generation.

The notebook includes evidence fusion using Reciprocal Rank Fusion (RRF) and deduplication. The design objective is to select retrieval behavior according to the question rather than apply one retrieval path to every information need.

```mermaid
flowchart TD
    Q[User query] --> C[Classify information need]
    C -->|Artifact-oriented| TD[Top-down retrieval]
    C -->|Evidence-oriented| BU[Bottom-up retrieval]
    C -->|Mixed or uncertain| B[Both retrieval paths]
    TD --> X[Context construction]
    BU --> X
    B --> F[Fuse and deduplicate evidence]
    F --> X
    X --> A[Answer generation]
```

The application backend currently uses a simpler route classifier and combines the returned context blocks when both paths are selected. It does not yet implement the notebook's full confidence-aware routing, structural expansion, or RRF-based fusion. Unifying these implementations is a pending integration task.

## 19. Live MCP enrichment

The application-facing RAG pipeline in `backend/rag/ask.py` can optionally expose read-only MCP tools during answer generation:

- **GitHub MCP:** `search_code`, `get_file_contents`, `get_repository_tree`, and `get_commit` provide live repository evidence when the query requires implementation details.
- **Context7 MCP:** `resolve-library-id` and `query-docs` provide external-library documentation when needed to understand the selected project code.

Repository candidates are identified from the question and retrieved source information, filtered against configured organizations or repositories, and passed to the model as the intended scope. Tool availability depends on repository candidates and configured credentials. The model can decide whether to call the tools. The GitHub token's permissions remain an important access boundary; a prompt-level repository restriction alone is not a hard enforcement mechanism.

```mermaid
flowchart TD
    Q[User query] --> R[Local Vector RAG]
    R --> E[Retrieved evidence and sources]
    Q --> S[Identify repository candidates]
    E --> S
    S --> M[Optional authorized MCP tools]
    E --> A[Answer generation]
    M --> A
    A --> O[Answer, sources, usage and MCP metadata]
```

The MCP configuration is documented in [`.env.example`](.env.example). `GITHUB_MCP_TOKEN` enables optional GitHub enrichment; `CONTEXT7_API_KEY` enables Context7 when GitHub enrichment is available. Use read-only, least-privilege access tokens. MCP is separate from the offline/indexed corpus and may reflect newer source code than the stored snapshot.

Unit tests for the application's MCP request construction and metadata handling are in `backend/rag/test_ask_mcp_enrichment.py`. They use mocked responses and do not by themselves demonstrate successful live MCP execution. The notebook does not yet use this enrichment as part of its RAG evaluation.

## 20. Experimental evaluation

The experimental notebook compares local retrieval strategies and an LLM with Web Search. Web Search uses external web evidence rather than local RAG. The notebook includes optional conversational chaining through `previous_response_id`, configurable context compaction, and resumable execution for the Web Search baseline. Comparable conversational retrieval and generation for all local RAG strategies are still pending.

The archived results are organized under [`backend/rag/tests_results/`](backend/rag/tests_results/):

| Directory | Questions | Configurations | Records |
| --- | ---: | ---: | ---: |
| `historical/` | 4 | 4 | 16 |
| `general_58_questions/` | 58 | 6 | 348 |
| `rubric_3_questions/` | 3 | 4 | 12 |
| **Total** | | | **376** |

The general evaluation includes Top-down and Bottom-up with GPT-5.5 and GPT-6.1 Sol, plus Hybrid Adaptive and Web Search with GPT-6.1 Sol. The three-question rubric evaluation uses GPT-6.1 Sol for all four approaches, with independent questions rather than a preserved conversation. One general Web Search record contains an execution error and is retained rather than discarded.

The two Web Search archives have been sanitized to remove signed URL query parameters and similar temporary access information. The original results are retained separately by the experimenter. This sanitation can affect direct access through those URLs without changing the evaluation questions or intentionally removing records.

Current notebook runs write model-specific result files in the working directory. The archived results above are not automatically managed by the notebook. Do not overwrite archived evaluations when running new experiments. Record the model, corpus snapshot, retrieval settings, tool settings, conversation policy, and execution date for future runs.

A frozen dissertation corpus is maintained separately for research comparability. The operational synchronization workflow must not update that corpus. Results from different corpus versions or tool configurations should not be treated as directly comparable without documenting the experimental conditions.

## 21. Source synchronization

The [`docuhub_sync_system/`](docuhub_sync_system/) subsystem keeps the chatbot's operational knowledge base aligned with three sources: CIROH Hub documentation, CIROH GitHub repositories, and HydroShare Research Portal resources. It detects new, modified, and removed content; generates artifacts, chunks, summaries, and embeddings; and records token usage and estimated OpenAI cost. Scientific publication synchronization through Zotero is a planned fourth source integration.

Read the full [synchronization system documentation](docuhub_sync_system/README.md) for requirements, setup, configuration, migration, dashboard, recovery, and testing instructions. When following its branch-selection instructions in a consolidated checkout, remain on the intended consolidated branch rather than switching back to the original synchronization feature branch.

### 21.1. Environment and safety

The synchronization subsystem requires Python 3.11 or newer, Node.js 18 or newer and npm, Git, a compatible PostgreSQL database, and an OpenAI API key. A GitHub token can increase API rate limits; HydroShare authentication is optional for public resources. Configure `docuhub_sync_system/.env` separately, using the template in that directory. All synchronization commands below assume `docuhub_sync_system/` as the working directory and its Python environment is active.

**Before any database-writing operation:** verify the target host, database, schema, user permissions, and migration status; take a fresh backup; and confirm the target is not the frozen dissertation database. For an existing operational or Azure database, prefer the reviewable two-phase workflow. Merely incorporating these scripts into Git does not apply migrations or update any database.

### 21.2. Dashboard

The synchronization dashboard is a separate operator interface, not the chat frontend. It communicates with a local FastAPI backend rather than connecting directly to PostgreSQL. After completing the environment and database checks, start it from `docuhub_sync_system/`:

```bash
# Terminal 1: synchronization backend
python -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8001 --reload
```

```bash
# Terminal 2: from docuhub_sync_system/
cd dashboard/frontend
npm install
npm run dev -- --host 127.0.0.1
```

Open http://127.0.0.1:5173 (or the address printed by Vite). CIROH Hub is always included in the dashboard's **Run synchronization** workflow. GitHub repository artifacts and HydroShare Research Portal resources are opt-in choices and are off by default.

**Run synchronization can update the configured database in the same workflow.** Do not select this action against an unverified target or use it as a read-only preview.

### 21.3. Command-line source preparation

CIROH Hub:

```bash
python run_full_docuhub_refresh.py
```

This synchronizes CIROH Hub documentation and linked external content and creates a reviewable prepared bundle. It does not update PostgreSQL unless `--update-db` is supplied.

GitHub repositories:

```bash
python run_github_repository_sync.py --execute
```

This creates or updates repository artifact, description, and chunk snapshots. It does not update PostgreSQL.

HydroShare:

```bash
python run_hydroshare_sync.py
```

This creates or updates resource artifacts, chunks, and Research Portal memberships. It does not update PostgreSQL.

Prepare all three sources together:

```bash
python run_full_docuhub_refresh.py \
  --include-github-repositories \
  --include-hydroshare-resources \
  --use-github-token
```

The `--use-github-token` option assumes the token has been configured. Preparation may involve downloads and OpenAI summary/classification calls. After validation, the command saves a checksum-protected snapshot under `local_change_dashboard/prepared_syncs/<sync-id>/`. Repository generation supports checkpoint-based recovery.

### 21.4. Review and apply a prepared bundle

First preview and validate a specific bundle without connecting to PostgreSQL. Replace `SYNC_ID` with the actual identifier:

```bash
python apply_prepared_sync.py --bundle SYNC_ID
```

Only after reviewing the bundle, confirming the target schema, and backing up the intended database, apply it:

```bash
python apply_prepared_sync.py --bundle SYNC_ID --execute
```

The apply stage validates the saved files before connecting, reconciles active versions, preserves historical versions, and generates embeddings for inserted rows as configured. Unchanged rows are left intact, and portal memberships are reconciled for active HydroShare resources. Each database stage is transactional, but the full multi-source bundle is not a single cross-source transaction. Review application reports after each attempt; a later source can fail after an earlier source has committed.

For further details about safe retries, embedding reuse, large-removal safeguards, database configuration, and the dashboard, use the [subsystem README](docuhub_sync_system/README.md).

## 22. Database schema and migrations

Two schema definitions are currently present:

- [`backend/database/schema.sql`](backend/database/schema.sql): the original artifact–chunk schema used by the original database initialization notebook.
- [`docuhub_sync_system/Andres_implementation/schema 1.sql`](docuhub_sync_system/Andres_implementation/schema%201.sql): the synchronization-aligned schema, including active URL uniqueness, a `created_at` column, and HydroShare portal classifications.

The synchronization schema introduces a many-to-many relation for portal categories:

```mermaid
erDiagram
    TBLArtifacts ||--o{ TRLArtifactsHSResearchPortalTypes : belongs_to
    TBLHSResearchPortalTypes ||--o{ TRLArtifactsHSResearchPortalTypes : classifies
    TBLArtifacts {
        int idArtifact PK
        boolean isActive
        text URL
    }
    TRLArtifactsHSResearchPortalTypes {
        int idArtifact PK,FK
        int idHSResearchPortalType PK,FK
    }
    TBLHSResearchPortalTypes {
        int idHSResearchPortalType PK
        text HSResearchPortalType
    }
```

The [migration directory](docuhub_sync_system/Andres_implementation/migrations/) contains:

| Migration | Purpose |
| --- | --- |
| `001_active_url_versioning.sql` | Replaces the global URL uniqueness constraint with an index enforcing uniqueness among active artifacts. |
| `002_hydroshare_research_portal_types.sql` | Creates the HydroShare portal lookup and bridge tables and seeds required catalog values. |
| `003_rename_hydroshare_research_portal_tables.sql` | Renames older HydroShare portal tables to the application names where appropriate. |

Migration applicability and order depend on the actual target database. In environments with the older HydroShare table names, the synchronization documentation directs operators to run the rename migration before the catalog-creation migration. Do not execute all SQL files in filename order without reviewing the existing schema.

The two schema definitions and initialization routines are not yet interchangeable. In particular, the artifact type name for ID 1 differs (`CIROH Hub Page` vs. `DocuHub Page`), and the synchronization schema seeds only a subset of the original chunk-type catalog, omitting publication chunk types. The original `PopulateDB.ipynb` also checks only the four original core tables during initialization.

A pending consolidation task is to establish one canonical schema and compatible migrations, validate catalog names/IDs, and reconcile the database population workflow with the actual operational database structure. No live database schema validation is implied by this documentation.

## 23. End-to-end architecture

The following diagram summarizes the components included in the codebase and their intended relationships. It does not imply that all components already share a single implementation or have been deployed together.

```mermaid
flowchart TD
    H[CIROH Hub] --> SY[Incremental synchronization]
    G[GitHub repositories] --> SY
    D[HydroShare resources] --> SY
    P[Scientific publications] --> PI[Existing publication ingestion]
    P -. planned .-> Z[Zotero synchronization]
    Z -. planned .-> SY
    SY --> AJ[Artifact JSON and prepared bundles]
    SY --> CJ[Chunk JSON and prepared bundles]
    PI --> AJ
    PI --> CJ
    AJ --> DB[PostgreSQL / pgvector]
    CJ --> DB
    DB --> V[Artifact version history via isActive]
    DB --> R[Application RAG retrieval]
    DB --> N[Experimental RAG notebook]
    R --> TD[Top-down]
    R --> BU[Bottom-up]
    R --> HY[Hybrid]
    TD --> C[Context construction]
    BU --> C
    HY --> C
    C --> L[LLM response]
    MCP[Optional GitHub and Context7 MCP] --> L
    L --> API[FastAPI chat backend]
    API --> F[Chat frontend]
    N --> B[Experimental comparisons and archived results]
    W[LLM with Web Search baseline] --> B
    OP[Synchronization dashboard] --> SY
```

## 24. Development status and next steps

| Component | Status |
| --- | --- |
| Artifact–chunk data model, summaries, source metadata, embeddings | Implemented |
| Original ingestion of the four source families | Implemented |
| Incremental CIROH Hub, GitHub, and HydroShare synchronization | Implemented in the synchronization subsystem; deployment and operational validation remain separate tasks |
| HydroShare discovery and many-to-many portal classifications | Implemented in the notebook and synchronization subsystem |
| Top-down and Bottom-up retrieval | Implemented in notebook and application backend |
| Adaptive and dual-evidence Hybrid retrieval, RRF, structural expansion | Implemented in the experimental notebook; full backend parity pending |
| Optional GitHub MCP and Context7 MCP | Implemented in the application backend; live integration validation pending |
| Web Search baseline, optional conversation chaining and compaction | Implemented in the experimental notebook; independent and conversational conditions must be distinguished |
| FastAPI chat service, docked frontend, token/cost reporting | Implemented as development components |
| Backend conversational retrieval and generation | Pending; a frontend session identifier or locally persisted chat is not server-side conversation memory |
| Canonical database schema and initialization workflow | Pending reconciliation and validation against operational PostgreSQL |
| Shared retrieval engine for notebook and backend | Pending |
| Incremental scientific publication synchronization via Zotero | Planned |
| End-to-end integration testing, deployment and operational scheduling | Pending verification |

The repository remains an active development version. The notebook is retained as an experimental reference; reusable retrieval functionality should ultimately be shared by the notebook and application backend. Synchronization, operational deployment, and experimental evaluation should remain distinguishable so that updates to the operational corpus do not compromise the reproducibility of frozen research experiments.
