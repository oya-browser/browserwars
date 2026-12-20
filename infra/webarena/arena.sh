#!/usr/bin/env bash
# Use the operator's numeric identity for the two read-only credential mounts.
set -euo pipefail
cd "$(dirname "$0")"
export LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)"
exec docker compose --file compose.yaml "$@"
