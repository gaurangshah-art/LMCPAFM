# Deployment Runbook

This runbook covers the exact backend migration commands for:

- a new environment with an empty database
- an existing environment that already has the current schema but no Alembic history yet

Examples below use PowerShell and the repository virtual environment.

## Required Environment Variables

Set these before running migrations or starting the backend:

```powershell
$env:DATABASE_URL = "sqlite:///database/LMCPAFM.db"
$env:JWT_SECRET_KEY = "replace-with-a-real-secret"
$env:JWT_EXPIRE_MINUTES = "60"
$env:CORS_ALLOW_ORIGINS = "https://your-frontend.example.com"
```

For PostgreSQL, set `DATABASE_URL` to a SQLAlchemy-compatible connection string such as:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://user:password@host:5432/lmcpafm"
```

## Install Dependencies

```powershell
Set-Location C:/LMCPAFM
./.venv-1/Scripts/python.exe -m pip install -r requirements.txt
```

## Backend Environment File

Copy `.env.example` to `.env` and fill in production values before deployment.

The sample `.env.example` uses `sqlite:////data/LMCPAFM.db` so the compose deployment stores SQLite data in a named Docker volume instead of the container filesystem.

```powershell
Set-Location C:/LMCPAFM
Copy-Item .env.example .env
```

## New Environment

Use this when the target database is empty and has no application tables yet.

1. Apply the full schema baseline:

```powershell
Set-Location C:/LMCPAFM
./.venv-1/Scripts/python.exe -m alembic upgrade head
```

2. Start the backend:

```powershell
Set-Location C:/LMCPAFM
./.venv-1/Scripts/python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000
```

## Existing Environment Without Alembic History

Use this only when the database already contains the current LMCPAFM schema and data, but does not yet have an `alembic_version` table.

1. Back up the database first.

2. Stamp the current schema as the Alembic baseline without changing tables:

```powershell
Set-Location C:/LMCPAFM
./.venv-1/Scripts/python.exe -m alembic stamp head
```

3. For all future releases, apply migrations normally:

```powershell
Set-Location C:/LMCPAFM
./.venv-1/Scripts/python.exe -m alembic upgrade head
```

4. Start the backend:

```powershell
Set-Location C:/LMCPAFM
./.venv-1/Scripts/python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000
```

## Bootstrap The First User

Use the bootstrap script after migrations complete to create the initial account for a fresh deployment.

```powershell
Set-Location C:/LMCPAFM
./.venv-1/Scripts/python.exe scripts/bootstrap_first_user.py \
	--name "Initial Staff" \
	--email "admin@example.com" \
	--password "replace-with-a-strong-password" \
	--roles "staff,iaec"
```

If the user already exists and should be updated in place, add `--update-if-exists`.

## Check Migration State

Show the current database revision:

```powershell
Set-Location C:/LMCPAFM
./.venv-1/Scripts/python.exe -m alembic current
```

Show available revisions:

```powershell
Set-Location C:/LMCPAFM
./.venv-1/Scripts/python.exe -m alembic history
```

## Frontend Build

Build the frontend before deploying static assets:

```powershell
Set-Location C:/LMCPAFM/frontend
npm install
npm run build
```

Set the frontend API target at build time:

```powershell
$env:VITE_API_BASE_URL = "https://your-backend.example.com"
```

## Backend Docker Build

Build the backend image from the repository root:

```powershell
Set-Location C:/LMCPAFM
docker build -t lmcpafm-backend .
```

Run the backend container with the environment file:

```powershell
Set-Location C:/LMCPAFM
docker run --rm -p 8000:8000 --env-file .env lmcpafm-backend
```

The container startup script (`scripts/docker_entrypoint.sh`) runs `alembic upgrade head` before starting Uvicorn. The Docker healthcheck allows up to **120s** for migrations on first boot.

### Staging release (one command on the VM)

After merging fixes to the branch you deploy from (recommended: `main`):

```bash
cd /opt/lmcpafm
git pull
bash scripts/deploy_staging.sh
```

Until `cursor/iaec-add-num-71772` is merged into `main`, deploy explicitly:

```bash
DEPLOY_BRANCH=cursor/iaec-add-num-71772 bash scripts/deploy_staging.sh
```

Do **not** use `DEPLOY_NO_CACHE=1` routinely (10–20 min `npm ci`). Use it only if students still see an old UI after a normal deploy.

### If `backend` is unhealthy on staging

1. **Pull latest code** on the VM (`git pull`) so Alembic has a single head (`c9d0e1f2a3b4` after `d1e2f3a4b5c6`).
2. **Read logs** (migration errors appear before Uvicorn starts):

   ```bash
   sudo docker compose -f compose.yaml -f compose.postgres.yaml -f compose.prod.yaml logs backend --tail 120
   ```

3. **Rebuild without cache** if the build log shows only `CACHED` layers and you expect new code:

   ```bash
   sudo docker compose -f compose.yaml -f compose.postgres.yaml -f compose.prod.yaml build --no-cache backend frontend
   sudo docker compose -f compose.yaml -f compose.postgres.yaml -f compose.prod.yaml up -d backend frontend
   ```

4. **Check readiness** from the host:

   ```bash
   curl -s http://127.0.0.1:8000/health/ready
   ```

Common failure: `alembic upgrade head` exits (duplicate table/column, or multiple heads). Fix the DB revision or deploy the merged migration chain, then recreate the backend container.

**Form B PDF download returns 400 (`Attachment file not found on disk`):** Uploaded PDFs must live on the persistent volume. `compose.yaml` sets `FORMB_ATTACHMENT_DIR=/data/form_b_attachments` (same `lmcpafm_data` volume as the DB). After a redeploy without this variable, funding-proof rows may exist in Postgres while files are missing — upgrade backend and recreate the container with current compose, then retry download (main Form B PDF still generates; funding annex is skipped if the file is gone).

**Port / healthcheck:** In `.env`, `PORT` is only the **host** port mapped to container `8000`. The API always listens on **8000 inside the container**. If logs show `Uvicorn ... port 8001` while healthchecks probe `8000`, the backend stays **unhealthy** — set `PORT` in compose to `8000` internally (current `compose.yaml`) or use `compose.oracle.yaml`, which forces `PORT: 8000` in the container.

The image also includes a Docker healthcheck that probes `GET /health/ready` on the local container port.

The backend now exposes three health endpoints:

- `GET /health/live` for process liveness
- `GET /health/ready` for database-aware readiness
- `GET /health` for a simple combined app status payload

## Backend Docker Compose

Bring up the backend with the production compose file:

```powershell
Set-Location C:/LMCPAFM
docker compose up -d --build
```

Inspect service health:

```powershell
Set-Location C:/LMCPAFM
docker compose ps
```

Stop the stack:

```powershell
Set-Location C:/LMCPAFM
docker compose down
```

## Backend Docker Compose With PostgreSQL

Use the PostgreSQL override if you want the containerized deployment to run against Postgres instead of SQLite.

Bring up the backend and database:

```powershell
Set-Location C:/LMCPAFM
docker compose -f compose.yaml -f compose.postgres.yaml --env-file .env up -d --build
```

The override adds a `postgres` service and points the backend `DATABASE_URL` at that container.

Stop the PostgreSQL-backed stack:

```powershell
Set-Location C:/LMCPAFM
docker compose -f compose.yaml -f compose.postgres.yaml down
```

## Full-Stack Development Compose

Use the dev override to run the backend and Vite frontend together for local development.

```powershell
Set-Location C:/LMCPAFM
docker compose -f compose.yaml -f compose.dev.yaml --env-file .env.example up --build
```

This exposes:

- backend on `http://localhost:8000`
- frontend on `http://localhost:5173`

The frontend waits for the backend service to become healthy before starting.

Stop the dev stack:

```powershell
Set-Location C:/LMCPAFM
docker compose -f compose.yaml -f compose.dev.yaml down
```

## Full-Stack Production Compose

Use the production frontend override to run the backend and a static frontend container together.

```powershell
Set-Location C:/LMCPAFM
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env up -d --build
```

This exposes:

- backend on `http://localhost:8000`
- production frontend on `http://localhost:8080`

The frontend image is built from the `frontend` workspace and serves the Vite build through Nginx.

Stop the production web stack:

```powershell
Set-Location C:/LMCPAFM
docker compose -f compose.yaml -f compose.prod.yaml down
```

## Important Notes

- Do not run `alembic stamp head` on a brand-new empty database. Use `alembic upgrade head` instead.
- Do not run `alembic upgrade head` against an old pre-Alembic database unless you have either stamped it already or verified that its schema does not conflict with the baseline migration.
- `alembic stamp head` should be a one-time action for an existing database that already matches the baseline schema.
- Take a backup before stamping or upgrading any database that contains real data.