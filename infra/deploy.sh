#!/usr/bin/env bash
# Operator-only dev deployment or production preview. GitHub Actions promotes main.
#
# Backend first, always: the frontend Worker declares a service binding to the backend Worker, and
# binding to a Worker that does not exist yet is a deploy-time failure, not a runtime one.
set -euo pipefail

env="${1:-}"
case "$env" in
  dev|prod) ;;
  *) echo "usage: infra/deploy.sh dev|prod" >&2; exit 2 ;;
esac

root="$(cd "$(dirname "$0")/.." && pwd)"

if [ "$env" = "prod" ]; then
  # An operator preview must not change traffic or supersede an Actions deployment.
  (cd "$root/backend"  && bunx wrangler versions upload --env prod)
  (cd "$root/frontend" && bunx opennextjs-cloudflare build && bunx wrangler versions upload --env prod)
  echo
  echo "Uploaded preview versions only. Push to main for a verified production deployment."
  exit 0
fi

(cd "$root/backend"  && bunx wrangler deploy --env dev)
(cd "$root/frontend" && bunx opennextjs-cloudflare build && bunx wrangler deploy --env dev)
