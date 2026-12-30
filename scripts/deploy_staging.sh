#!/usr/bin/env bash
# One repeatable staging release — run on the Ubuntu VM as ubuntu user (uses sudo for docker).
#
# Usage:
#   cd /opt/lmcpafm && bash scripts/deploy_staging.sh
#
# Optional environment:
#   DEPLOY_BRANCH=main          Git branch to deploy (default: current checkout)
#   DEPLOY_NO_CACHE=1           Slow full rebuild (only if UI still stale after normal deploy)
#   APP_DIR=/opt/lmcpafm        Repository path on server

set -euo pipefail

APP_DIR="${APP_DIR:-/opt/lmcpafm}"
DEPLOY_BRANCH="${DEPLOY_BRANCH:-}"
COMPOSE=( -f compose.yaml -f compose.postgres.yaml -f compose.prod.yaml )
if [[ -f "${APP_DIR}/compose.oracle.yaml" ]]; then
  COMPOSE+=( -f compose.oracle.yaml )
fi

BUILD_ARGS=()
if [[ "${DEPLOY_NO_CACHE:-0}" == "1" ]]; then
  BUILD_ARGS+=( --no-cache )
fi

cd "$APP_DIR"

echo "==> Fetching git..."
git fetch origin

if [[ -n "$DEPLOY_BRANCH" ]]; then
  git checkout "$DEPLOY_BRANCH"
  git pull origin "$DEPLOY_BRANCH"
else
  git pull
fi

COMMIT="$(git log -1 --oneline)"
echo "==> Deploying: $COMMIT"

echo "==> Building backend + frontend (cached layers; set DEPLOY_NO_CACHE=1 for full rebuild)..."
sudo docker compose "${COMPOSE[@]}" build "${BUILD_ARGS[@]}" backend frontend

echo "==> Restarting containers..."
sudo docker compose "${COMPOSE[@]}" up -d --force-recreate backend frontend

sleep 8

HEALTH_PORT="${PORT:-8001}"
if ! curl -sf "http://127.0.0.1:${HEALTH_PORT}/health/ready" >/dev/null; then
  HEALTH_PORT=8000
  curl -sf "http://127.0.0.1:${HEALTH_PORT}/health/ready" >/dev/null
fi

echo "==> Health (port ${HEALTH_PORT}):"
curl -s "http://127.0.0.1:${HEALTH_PORT}/health/ready" || true
echo ""

sudo docker compose "${COMPOSE[@]}" ps

cat <<'EOF'

==> Deploy finished.
    Students: Ctrl+Shift+R on https://lmcpafm-staging.lmcp.ac.in
    Smoke test: Form B Step 2b -> Continue to study groups (no animal_rationale error)
                Review page shows checklist (not JSON)

EOF