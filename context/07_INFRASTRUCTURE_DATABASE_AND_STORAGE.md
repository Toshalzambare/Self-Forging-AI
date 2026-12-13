# 07. Infrastructure, Database & Storage Architecture

## 1. Container & Infrastructure Topology

The platform orchestrates its supporting data services and sandbox environments via Docker Compose (`docker-compose.yml`):

```
                   ┌───────────────────────────────────────┐
                   │         Docker Compose Services       │
                   └──────────────────┬────────────────────┘
                                      │
     ┌────────────────────────────────┼────────────────────────────────┐
     ▼                                ▼                                ▼
┌───────────────────────┐  ┌───────────────────────┐  ┌───────────────────────┐
│     sfa_postgres      │  │       sfa_minio       │  │  sfa_sandbox_builder  │
│  - Image: 16-alpine   │  │  - Image: chainguard  │  │  - Context: /sandbox  │
│  - Port: 5432         │  │  - Port: 9000 (API)   │  │  - Tag: sfa-sandbox   │
│  - Volume: pg_data    │  │  - Port: 9001 (Web)   │  │  - Python 3.11 +      │
│  - Health: pg_isready │  │  - Volume: minio_data │  │    pytest, pydantic   │
└───────────────────────┘  └───────────┬───────────┘  └───────────────────────┘
                                       │ depends_on
                                       ▼
                           ┌───────────────────────┐
                           │    sfa_minio_init     │
                           │  - Image: minio/mc    │
                           │  - Creates buckets:   │
                           │    * user-documents   │
                           │    * tool-archives    │
                           │  - Exits with 0       │
                           └───────────────────────┘
```

---

## 2. PostgreSQL 16 Relational Schema

Database persistence is managed through **SQLAlchemy 2.0 Async** ORM with **Alembic** migrations. All tables enforce foreign keys with `ondelete="CASCADE"` linked to the tenant `users.id`.

### 2.1 Entity Relationship Diagram

```
┌──────────────────┐       1:N       ┌──────────────────┐
│      users       ├────────────────►│  user_sessions   │
└────────┬─────────┘                 └──────────────────┘
         │
         │ 1:N                       1:N
         ├──────────────────────────────────────────────┐
         ▼                                              ▼
┌──────────────────┐       1:N       ┌──────────────────┴───────────────┐
│  conversations   ├────────────────►│ conversation_attachments         │
└────────┬─────────┘                 └──────────────────────────────────┘
         │
         │ 1:N
         ▼
┌──────────────────┐
│     messages     │
└──────────────────┘

┌──────────────────┐       ┌──────────────────┐       ┌──────────────────┐
│      tools       │       │  activity_logs   │       │    providers     │
└──────────────────┘       └──────────────────┘       └──────────────────┘
```

### 2.2 Table Specifications

1. **`users`**: Multi-tenant identity store. Stores `email`, `username`, bcrypt password hash, Google OAuth ID, and timestamps.
2. **`user_sessions`**: Active session tracker. Stores `user_id`, cryptographically hashed refresh token, `ip_address`, `user_agent`, `is_revoked`, and expiration date.
3. **`conversations`**: Chat thread catalog. Stores `user_id`, `title`, `is_pinned`, and timestamps.
4. **`messages`**: Chronological chat history. Stores `conversation_id`, `role` (`user`, `assistant`, `system`), text `content`, and **`forge_data` JSONB** (persisting `thinking_log`, `sandbox_logs`, `generated_code`, `tests_passed`, `tool_id`, and metrics).
5. **`conversation_attachments`**: Metadata for uploaded user documents. Stores `conversation_id`, `user_id`, `filename`, `content_type`, `size_bytes`, `s3_key`, and `extracted_text`.
6. **`tools`**: Dynamic per-user tool registry. Stores `name`, `description`, `code`, `schema`, `tests`, `reuse_count`, `success_rate`, `gate_score`, `status` (`active`/`inactive`), and `user_id`.
7. **`activity_logs`**: System audit trail. Stores `session_id`, `user_id`, `event_type`, `tool_name`, `status`, `duration_ms`, `error_message`, and `trace_details` JSONB.

---

## 3. MinIO S3 Object Storage

* **`user-documents` Bucket**: Stores raw attached files (PDF, CSV, JSON, Markdown). Documents are extracted in-memory upon upload and injected into `document_context` for agent tool synthesis.
* **`tool-archives` Bucket**: Stores `.sfatool` JSON bundles and zipped tool packages for export and cross-instance distribution.

---

## 4. Pre-Cached Docker Sandbox (`sfa-sandbox:latest`)

* **Base**: `python:3.11-slim`
* **Pre-Bake Optimization**: Pytest, Pydantic, Requests, and standard math libraries are pre-installed during image build (`Dockerfile.sandbox`), eliminating runtime `pip install` network latency.
* **Startup Latency**: Container tests execute in `< 1.2 seconds` compared to 15+ seconds with on-demand installations.
* **Zero-Network Isolation**: Executed with `--network none` and `--memory 512m`.

---

## 5. One-Click Operational Automation

The repository includes cross-platform launcher scripts for effortless startup and shutdown:

* **[run.bat](file:///c:/devlopment/Final%20Year%20Project/Self-Forging-AI/run.bat)**:
  1. Starts Docker Compose services (Postgres, MinIO, Sandbox image).
  2. Waits for PostgreSQL and MinIO health checks to pass.
  3. Launches FastAPI backend inside `backend/.venv` on `http://localhost:8000`.
  4. Launches Vite frontend dev server on `http://localhost:5173`.
  5. Automatically opens the default browser to the web app.
* **[stop.bat](file:///c:/devlopment/Final%20Year%20Project/Self-Forging-AI/stop.bat)**:
  1. Gracefully terminates Node.js and Python processes running on ports 5173 and 8000.
  2. Stops all Docker containers via `docker-compose down`.
