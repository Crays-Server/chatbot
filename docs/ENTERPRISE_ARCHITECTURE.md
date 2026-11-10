# Current hybrid architecture

The project remains one modular FastAPI application plus a separately runnable ingestion worker. Calendar facts always use the existing deterministic engine and imported SQL records. Knowledge features are optional and require authenticated tenant identity; model selection never replaces calendar authority.

An optional [semantic understanding layer](SEMANTIC_UNDERSTANDING.md) now separates the requested action from festival/date/Rasi entities. Its configured vLLM output is Pydantic-validated and converted to a repository-backed execution plan; model date candidates are ignored. Last-answer context stores the actual returned date rather than a search-window boundary. The local app currently uses the labelled deterministic fallback because no real model endpoint has been configured.

```mermaid
flowchart TD
    UI[Existing multilingual browser UI] --> API[FastAPI validation and security headers]
    API --> Auth[Verified OIDC/Cognito identity and tenant roles]
    API --> Limits[Redis shared IP limits]
    Auth --> Session[Redis versioned conversation state]
    Session --> Router[Conservative orchestrator]
    Router --> Calendar[Existing ChatService and Repository]
    Calendar --> SQL[(PostgreSQL calendar and source provenance)]
    Router --> Retrieval[Authorized SQL chunks and Qdrant hybrid search]
    Retrieval --> Rank[Configured BGE reranker adapter]
    Rank --> Model[Configured vLLM/Qwen provider]
    Model --> Validate[Exact quote validation and fresh citation authorization]
    Validate --> UI
    Writer[Authorized source writer] --> Upload[Bounded PDF/article upload]
    Upload --> Objects[S3 originals or local development storage]
    Upload --> Metadata[(SQL document versions, ACLs and status)]
    Upload --> Queue[SQS or local development jobs]
    Queue --> Worker[Isolated extraction and Unicode chunking]
    Worker --> Embed[Configured BGE-M3 embedding adapter]
    Embed --> Vectors[(Qdrant index)]
    Vectors --> Verify[Index identity verification before READY]
    Verify --> Metadata
```

The original 13 calendar/provenance tables are unchanged. Revision 0002 adds knowledge_documents and knowledge_chunks with independent metadata; source cells, approved corrections, reconciliation and fixed 2025–2027 coverage remain authoritative. PostgreSQL bootstrap names and explicit-ID sequences were corrected without removing constraints or editing schema_v1.py. SQLite remains available for development.

`calendar_chat/ai/` owns routing, conservative rewriting, prompts, provider abstraction and validation. `calendar_chat/rag/` owns file validation, extraction, storage/jobs, indexing, lexical/dense retrieval, reranking and evidence responses. `calendar_chat/security.py` centralizes verified identity and ACL policy. `sessions.py` adapts Redis to the existing conversation interface; `operations.py` owns deployment guards, headers, health and sanitized telemetry. `evaluation/` supplies independent fixture metrics. Existing calendar modules retain their responsibilities.

Redis sessions bind to verified tenant/subject and use opaque cookies, bounded JSON, expiry and ownership-checked commits. Shared rate limits use atomic Redis operations. Query-vector caching is optional; final answers/document text are not cached and authorization is recalculated. Redis failures do not silently create process-local replacement state. Development memory adapters remain explicit options.

Every private source read requires tenant equality and owner/user/role permission, including retrieval candidates, downloads and final citations. Admin does not cross tenants. The model receives only retrieved authorized evidence and has no tools or direct database access. Output must quote exact source substrings; invented prose, unknown citations and calendar occurrence assertions are rejected. Rechecking canonical text and access after generation prevents deletion races from publishing stale citations.

Generated knowledge output is currently extractive: labels localize to Tamil/Tanglish/English while quotes remain in their source language. No unreviewed prediction translation, unsupported calendar field or astronomical calculation is enabled. Real BGE/Qwen relevance, cross-language retrieval, Tanglish robustness and free-form translation quality remain acceptance work; fixture adapters are labeled and rejected in production.

The prepared AWS design uses an existing HTTPS gateway/VPC, a private CPU node, RDS, TLS Redis, S3, SQS, Cognito and CloudWatch, with Qdrant on appropriate private compute. GPU/model infrastructure is not provisioned. Single-node/single-AZ cost choices are explicit tradeoffs, not a high-availability claim. See [deployment and cost boundaries](AWS_DEPLOYMENT.md), [recovery procedures](BACKUP_AND_RECOVERY.md), and [executed status](../reports/enterprise/IMPLEMENTATION_STATUS.md).
