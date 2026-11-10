# Deployment readiness and approval boundary

This is configuration and locally executed validation, not an AWS deployment. No AWS resources were provisioned, model weights downloaded, external accounts connected, credentials committed, or notification messages sent. The owner explicitly selected local endpoint tests. Live identity/model acceptance, regional capacity, current price quotes and restore drills remain required before production approval.

## Local verification

```powershell
.\.venv\Scripts\python.exe -m pip install -c constraints.txt -r requirements-qa.txt -r requirements-aws.txt
.\.venv\Scripts\python.exe scripts/test_enterprise.py
docker build -t om-tamil-calendar:validation .
.\.venv\Scripts\python.exe scripts/smoke_container.py
```

The test runner creates disposable PostgreSQL, authenticated Redis and API-key-protected Qdrant containers on random loopback ports, executes every pytest case, and cleans up only its generated containers/volumes. It retains an existing calendar.local.db unchanged; if absent, prepare_local.py creates a new database from the tracked original workbook. The original frozen HTTP corpus additionally requires the preserved original SQLite binary identity; a newly generated database has equivalent imported records but a different file hash and must not silently replace that oracle identity. The original binary remains outside Git and must be restored from the retained backup to replay that exact frozen corpus. It was replayed locally against the unchanged original during this upgrade.

The Docker image uses a nonroot user, excludes workbook/database/documents/secrets from build context, installs tested constrained dependencies, exposes health checks and supports read-only root deployment. tzdata is explicit so relative dates work on minimal Linux images. The local Compose configuration uses private service networks and loopback-only API publishing. It intentionally uses development settings; it is not a production manifest. Set local POSTGRES_PASSWORD and URL-encoded DATABASE_URL in the shell or a private Compose .env file. Compose loads its .env for interpolation; the Python application still does not automatically load .env files.

```powershell
docker compose build
docker compose up -d postgres redis qdrant
docker compose --profile init run --rm bootstrap
docker compose up -d app
```

Initialization is an explicit administrative operation, never API startup. Identical imports verify and skip. Existing named volumes persist; do not run volume deletion commands to reset user data. Enable AUTH_MODE=development only for a loopback local demo, then HYBRID_AI_ENABLED=true, DOCUMENTS_ENABLED=true, RAG_ENABLED=true and LLM_BACKEND=extractive to exercise the fixture-based knowledge flow. Real self-hosted model endpoints replace those development adapters through configuration.

## Production configuration

For private enterprise knowledge, production startup requires OIDC, Redis sessions/shared rate limits, S3, SQS, explicit allowed hosts, TLS Redis and verified PostgreSQL TLS. RAG additionally requires real embedding/reranker/vector/generation endpoints; development model adapters are rejected. Private-network HTTP model endpoints require explicit ALLOW_PRIVATE_MODEL_HTTP=true and must remain on protected networks. Calendar-only legacy production can continue without private-document features, with its single-worker limitations documented.

Use `.env.production.example` as a placeholder reference, not a secret file. Deliver real values through a workload secret manager. Configure APP_ENV=production, ENTERPRISE_MODE=true, AUTH_MODE=oidc, SESSION_BACKEND=redis, RATE_LIMIT_BACKEND=redis, DOCUMENT_STORAGE=s3, INGESTION_JOBS=sqs and ALLOWED_HOSTS. Set trusted issuer/audience/JWKS plus the browser public-client PKCE configuration. For Cognito set AUTH_TOKEN_USE=access and AUTH_AUDIENCE to the application client ID. Cognito's ContentManager group maps to internal role "Content Manager" because group names cannot contain spaces.

Serve behind an existing HTTPS gateway; allow only that gateway security group to reach the API. The image disables forwarded-header trust by default. If a gateway supplies client addresses, explicitly configure Uvicorn's trusted proxy IPs and ensure direct backend access is blocked. Otherwise rate limiting groups users by gateway IP. No open CORS policy is needed for the same-origin frontend. The root page has CSP; all response paths, including rejected bodies/rate limits, receive security headers, no-store and generated request IDs.

Use a dedicated migration/import role and a serving role with SELECT on calendar/source tables. Private knowledge needs DML on knowledge tables; a separate SQS worker identity should own ingestion/index writes where operationally feasible. Queue/object/vector credentials are workload-scoped. Never give the app the RDS master credential. Run `python scripts/bootstrap_database.py /approved/calendar.xlsx` with administrative credentials, then switch to serving credentials. Do not run migrations concurrently. No source workbook/calendar replacement is performed by this release.

## Prepared AWS foundation

`deploy/aws/cloudformation.json` is locally linted configuration. It takes an existing VPC, application/private subnets, an existing HTTPS gateway security group, a dedicated application database secret ARN, callback URL and Cognito domain prefix. It prepares:

- One private CPU EC2 node with IMDSv2, encrypted EBS, SSM access and no SSH ingress.
- Private single-AZ PostgreSQL 16.15 with generated master password, encrypted storage, backups and deletion protection.
- Private single-node TLS/encrypted Redis with generated Secrets Manager token.
- Private encrypted/versioned S3 storage, encrypted SQS/DLQ, retained logs and non-notifying alarms.
- Cognito public PKCE client, mandatory software-token MFA, admin-only user creation, trusted groups and a minimal pre-token Lambda that refuses users without an immutable tenant assignment.

The template does not launch an application container, create a GPU, build a public gateway, send emails, create users, or assign tenant/role membership. Those are explicit operator steps after approval. Cognito account issuance must provide custom:tenant_id during privileged user creation; the V2 access-token hook adds the signed tenant claim. The application IAM role can read only the named application/Redis secrets and project storage/queue/log resources. It cannot read the master password secret. Use separate ECS task roles when moving from this budget-oriented single CPU host to multiple managed tasks.

The node AMI is ARM64, while the local image smoke test used Docker's available Linux architecture. Build and validate an ARM64 or multi-architecture image before using this node type. Provide private-subnet egress or VPC endpoints and a certificate/DNS-backed gateway; existing networking commitments are not created or priced by this template. Qdrant persistence and snapshot schedules on the CPU node require operator configuration. Production requires precreated collections and payload indexes; do not silently rebuild indexes at API startup. No template execution or live Cognito acceptance is claimed from lint/unit tests.

## Health, telemetry and scaling

GET /healthz tests process liveness. GET /readyz checks core database/session/rate dependencies and reports configured knowledge state. GET /readyz/knowledge returns 503 when knowledge is disabled/degraded; optional model failure does not remove a healthy calendar engine from service. Provider discovery probes configured vLLM /models when present. Readiness does not certify model quality or a complete S3/SQS/reranker end-to-end transaction; include synthetic authenticated knowledge checks in deployment acceptance.

JSON_LOGS=true emits sanitized JSON plus CloudWatch Embedded Metric Format for RequestCount, ErrorCount and LatencyMs, with bounded route templates and generated request IDs. No question/body/token/cookie/document content is emitted. Route IDs are normalized rather than raw document identifiers. Disable raw Uvicorn access logs as the image does. Configure the container awslogs driver or an agent to send stdout/stderr to the prepared log group; no live CloudWatch ingestion was performed. GET /api/admin/metrics exposes only the authenticated Admin's tenant and current process; it is not a distributed production metric backend.

Start with measured worker counts and database pool capacity. Redis sessions and limits are shared; model concurrency remains bounded per process, so total model capacity must account for replicas. For large corpora replace the current bounded in-process lexical scoring with measured PostgreSQL/search indexing and pagination; current retrieval explicitly fails oversized scopes rather than pretending absence. This release does not claim arbitrary-corpus scale or 500,000 simultaneous users.

## Cost assumptions

`deploy/aws/cost-assumptions.json` and `python scripts/estimate_cost.py` make the budget arithmetic explicit. The CPU foundation allowance is INR 32,000/month with INR 18,000 remaining against INR 50,000. These are planning allowances, not live regional SKU quotes. The example assumes 730 hours/month and INR 90/USD solely for sensitivity: a hypothetical USD 0.80/hour GPU costs INR 52,560/month by itself, or INR 84,560 with the CPU allowance. Only 250 GPU hours fit the remaining allowance at that assumed rate, before unvalidated extras. Embedding/reranker hardware, HA, taxes, support and networking commitments are not certified within that total.

Obtain current region-specific estimates and benchmark actual inference duty cycle before approving resources. Always-on self-hosted inference under INR 50,000 is **not validated**. Single-AZ/single-node choices are explicit availability tradeoffs; adding replicas, managed gateways, NAT, more storage or continuous GPUs can exceed the budget. Retained resources continue incurring charges after stack deletion until deliberately retired.

Official pricing inputs to review: [EC2](https://aws.amazon.com/ec2/pricing/on-demand/), [RDS PostgreSQL](https://aws.amazon.com/rds/postgresql/pricing/), [Cognito](https://aws.amazon.com/cognito/pricing/), [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/). PostgreSQL version reference: [RDS release notes](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-versions.html).
